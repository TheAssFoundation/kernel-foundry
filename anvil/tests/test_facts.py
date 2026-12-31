# SPDX-License-Identifier: GPL-2.0-only
"""Fact cards (facts.py): the text reader, the reader of return values, what spreads along calls, the stand-ins that
answer by a rule, and the trap checks with their own right and wrong examples. Most of it needs no corpus; the parts
that read a unit with the compiler's parser need libclang, the last class the `lab` corpus with `anvil facts build` run.
Written with AI assistance (Claude)."""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from anvil import facts

OUT = Path(os.environ.get('ANVIL_OUT', ROOT / 'out/anvil'))
HAVE = (OUT / 'corpus/lab' / facts.FILE).exists()
try:
    import clang.cindex      # noqa: F401
    from compression import zstd
    PARSER = True
except Exception:
    PARSER = False

FILE = '''// SPDX-License-Identifier: GPL-2.0
#include <linux/x.h>

#ifdef CONFIG_SMP
/**
 * queue_take() - take one entry off a queue
 * @q: the queue
 * @how: flags
 *
 * Longer words about it.
 *
 * Context: Any context. Takes and releases q->lock.
 * Return: 0 on success, -EAGAIN when the queue is empty.
 */
int queue_take(struct queue *q, int how)
{
	unsigned long flags;
	int ret = -EAGAIN;	/* not spin_lock(&nothing) here */

	lockdep_assert_held(&q->owner_lock);
	spin_lock_irqsave(&q->lock, flags);
	if (IS_ENABLED(CONFIG_QUEUE_STATS))
		q->taken++;
	if (!list_empty(&q->head)) {
		struct item *it = list_first_entry(&q->head, struct item, node);

		list_del(&it->node);
		ret = 0;
	}
	spin_unlock_irqrestore(&q->lock, flags);
	return ret;
}
#endif

/*
 * Caller must hold the mutex.
 */
static int fill(struct queue *q, const void __user *from, size_t n)
{
	void *p = kmalloc(n, GFP_KERNEL);

	if (!p)
		return -ENOMEM;
	if (copy_from_user(p, from, n)) {
		kfree(p);
		return -EFAULT;
	}
	q->data = p;
	q->stamp = jiffies;
	return 0;
}

/**
 * old_name() - something else
 * @gone: a parameter that is no more
 */
void renamed(struct queue *q)
{
	mutex_lock(&q->mutex);
	if (q->bad)
		goto out;
	rcu_read_lock();
	WRITE_ONCE(q->seen, READ_ONCE(q->seen) + 1);
	rcu_read_unlock();
out:
	return;
}
'''
LINES = FILE.split('\n')


def rec(name, params, ret='int', **more):
    """A census record for a function of FILE."""
    a = next(i for i, l in enumerate(LINES) if re.search(r'\b' + name + r'\(', l) and not l.lstrip().startswith(('*', '/')))
    e = next(i for i in range(a, len(LINES)) if LINES[i] == '}')
    d = dict(name=name, key='t/q.c::' + name, file='t/q.c', line=a + 1, end=e + 1, params=[dict(name=p) for p in params],
             ret=dict(kind=ret, bits=32, signed=True), calls=[], writes=[], externs=[])
    d.update(more)
    return d


class Text(unittest.TestCase):
    def test_comments_and_text_are_blanked_and_every_line_stays_in_place(self):
        src = 'a = "x /* y */"; /* b\n c */ d = \'"\'; // e\nf'
        got = facts.bare(src)
        self.assertEqual(len(got), len(src))
        self.assertEqual(got.count('\n'), src.count('\n'))
        self.assertNotIn('y', got); self.assertNotIn('b', got); self.assertNotIn('e', got)
        self.assertIn('a = "', got); self.assertIn('d = ', got); self.assertTrue(got.endswith('f'))

    def test_locks_sleeps_and_notes_are_found_with_the_line_that_proves_each(self):
        t = facts.text_facts(rec('queue_take', ['q', 'how']), LINES, {'CONFIG_SMP': 'not set', 'CONFIG_QUEUE_STATS': 'y'})
        self.assertEqual([(o['name'], o['what'], o['on']) for o in t['locks']], [('spin_lock_irqsave', 'take', '&q->lock'), ('spin_unlock_irqrestore', 'release', '&q->lock')])
        for o in t['locks']:      # the proof is the file, the line and what stands there
            self.assertIn(o['name'], LINES[o['proof'][1] - 1])
            self.assertEqual(o['proof'][0], 't/q.c')
        self.assertEqual([a['name'] for a in t['asserts']], ['lockdep_assert_held'])
        self.assertEqual(t['asserts'][0]['on'], '&q->owner_lock')
        names = [n['name'] for n in t['notes']]
        self.assertIn('list_first_entry', names); self.assertIn('list_del', names); self.assertIn('spin_lock_irqsave', names)
        self.assertEqual(t['sleeps'], [], 'a spinlock does not sleep, and a name inside a comment is no call')
        self.assertEqual({w['param'] for w in t['writes']}, {'q'})

    def test_the_configuration_around_and_inside_a_function_is_named_with_its_value_here(self):
        t = facts.text_facts(rec('queue_take', ['q', 'how']), LINES, {'CONFIG_QUEUE_STATS': 'y'})
        got = {(c['option'], c['here']) for c in t['config']}
        self.assertEqual(got, {('CONFIG_SMP', 'not set'), ('CONFIG_QUEUE_STATS', 'y')})
        around = next(c for c in t['config'] if c['option'] == 'CONFIG_SMP')
        self.assertIn('#ifdef CONFIG_SMP', LINES[around['proof'][1] - 1])
        self.assertEqual(facts.text_facts(rec('fill', ['q', 'from', 'n']), LINES, {})['config'], [], 'the #endif closed it')

    def test_a_kernel_doc_comment_is_read_into_its_parts(self):
        d = facts.text_facts(rec('queue_take', ['q', 'how']), LINES)['doc']
        self.assertEqual(d['kind'], 'kernel-doc')
        self.assertEqual(d['summary'], 'take one entry off a queue')
        self.assertEqual(set(d['params']), {'q', 'how'})
        self.assertTrue(d['sections']['Return'][0].startswith('0 on success, -EAGAIN'))
        self.assertTrue(d['sections']['Context'][0].startswith('Any context.'))
        self.assertIn('Return:', LINES[d['sections']['Return'][1] - 1])
        self.assertEqual(d['stale'], [])

    def test_a_comment_about_another_function_or_other_parameters_is_called_stale(self):
        d = facts.text_facts(rec('renamed', ['q'], ret='void'), LINES)['doc']
        self.assertEqual(len(d['stale']), 2)
        self.assertIn('old_name', d['stale'][0]); self.assertIn('gone', d['stale'][1])

    def test_text_under_a_conditional_that_is_off_says_nothing_about_the_function(self):
        src = ['int acl(struct inode *inode)', '{', '#ifdef CONFIG_ACL', '\tif (IS_ERR(inode))', '\t\treturn PTR_ERR(inode);', '\tmutex_lock(&inode->m);', '#endif', '\treturn -EAGAIN;', '}']
        r = dict(name='acl', key='t/a.c::acl', file='t/a.c', line=1, end=9, params=[dict(name='inode')], ret=dict(kind='int', bits=32, signed=True), calls=[], writes=[], externs=[])
        off = facts.text_facts(r, src, {})
        self.assertEqual((off['notes'], off['locks'], off['sleeps'], off['dead']), ([], [], [], 3))
        self.assertEqual([(c['option'], c['here']) for c in off['config']], [('CONFIG_ACL', 'not set')], 'the conditional itself is a fact')
        on = facts.text_facts(r, src, {'CONFIG_ACL': 'y'})
        self.assertEqual([n['name'] for n in on['notes']], ['IS_ERR', 'PTR_ERR'])
        self.assertEqual(on['dead'], 0)
        self.assertEqual(len(facts.text_facts(r, src)['notes']), 2, 'without a configuration nothing is called off')

    def test_a_macro_call_on_the_line_above_is_another_function(self):
        src = ['DEFINE_FREE(kfree, void *, if (!IS_ERR_OR_NULL(_T)) kfree(_T))', 'DEFINE_FREE(kfree_sensitive, void *, if (_T) kfree_sensitive(_T))', '', 'static inline int', 'two(int x)', '{', '\treturn x;', '}']
        r = dict(name='__free_kfree_sensitive', key='h::f', file='h', line=2, end=2, params=[dict(name='p')], ret=dict(kind='void'), calls=[], writes=[], externs=[])
        self.assertEqual(facts.span(src, r), (1, 1, 1))
        self.assertEqual(facts.text_facts(r, src)['notes'], [])
        self.assertEqual(facts.span(src, dict(line=5, end=8)), (3, 3, 7), 'a return type on its own line still belongs to it')

    def test_which_of_several_definitions_this_build_compiles(self):
        pack = {'include/linux/p.h': '#ifdef CONFIG_PREEMPTION\n#define preempt_enable() two_steps()\n#elif defined(CONFIG_PREEMPT_COUNT)\n#define preempt_enable() one_step()\n#else\n#define preempt_enable() barrier()\n#endif\n',
                'scripts/x.h': '#define container_of(p, t, m) host_copy\n', 'include/linux/c.h': '#ifndef CONFIG_SMP\n#define container_of(p, t, m) kernel\n#endif\n'}
        self.assertEqual(facts.defined_in(pack, {'CONFIG_PREEMPTION': 'y'})['preempt_enable'], ('include/linux/p.h', 2))
        self.assertEqual(facts.defined_in(pack, {'CONFIG_PREEMPT_COUNT': 'y'})['preempt_enable'], ('include/linux/p.h', 4))
        self.assertEqual(facts.defined_in(pack, {})['container_of'], ('include/linux/c.h', 2), 'not the copy of a program of the build machine')
        self.assertNotIn('container_of', facts.defined_in(pack, {'CONFIG_SMP': 'y'}))
        for expr, want in (('defined(CONFIG_A) && !defined(CONFIG_B)', True), ('IS_ENABLED(CONFIG_B) || defined(__KERNEL__)', None), ('BITS_PER_LONG == 64', None), ('!defined(CONFIG_A)', False)):
            self.assertIs(facts._three(expr, {'CONFIG_A': 'y'}), want, expr)

    def test_a_plain_comment_is_kept_as_what_it_mentions(self):
        d = facts.text_facts(rec('fill', ['q', 'from', 'n']), LINES)['doc']
        self.assertEqual(d['kind'], 'comment')
        self.assertTrue(any('must hold' in m[1] for m in d['mentions']))

    def test_sleeping_is_proven_by_the_allocation_and_the_user_copy(self):
        t = facts.text_facts(rec('fill', ['q', 'from', 'n']), LINES)
        c = facts.card(rec('fill', ['q', 'from', 'n']), t)
        self.assertEqual(c['sleeps']['answer'], 'yes')
        self.assertIn('copy_from_user', LINES[c['sleeps']['proof'][0][1] - 1])
        self.assertEqual([g['name'] for g in t['gfp']], ['GFP_KERNEL'])
        self.assertEqual(list(c['depends']), ['time'])
        self.assertEqual(t['errnos'], ['EFAULT', 'ENOMEM'])


def card(name, calls=(), sleeps=None, file='a.c', rets=None, ret='int', indirect=False):
    r = dict(name=name, key=f'{file}::{name}', file=file, line=10, end=20, params=[], ret=dict(kind=ret, bits=32, signed=True), calls=list(calls), writes=[], externs=[])
    text = dict(sleeps=[dict(name=sleeps, why='sleeps', proof=[file, 12, sleeps + '();'])] if sleeps else [])
    ast = dict(calls={n: [11] for n in calls}, indirect=[13] if indirect else [], asm=[], rets=rets if rets is not None else [(15, dict(facts._empty(), ints=[0], calls=[]))])
    return facts.card(r, text, ast)


def cards(*cs):
    d = {c['key']: c for c in cs}
    facts.close(d)
    return d


def ret(line=15, **kw):
    v = facts._empty()
    v.update(kw)
    return (line, dict(v, ints=sorted(v['ints']), calls=sorted(v['calls'])))


class Across(unittest.TestCase):
    def test_only_its_own_text_makes_a_yes_and_a_sleeping_callee_is_the_reason_of_an_unknown(self):
        d = cards(card('top', ['mid']), card('mid', ['low']), card('low', sleeps='msleep'))
        self.assertEqual([d[f'a.c::{n}']['sleeps']['answer'] for n in ('low', 'mid', 'top')], ['yes', 'unknown', 'unknown'])
        why = d['a.c::mid']['sleeps']
        self.assertIn('calls `low`, whose own text may sleep', why['why'])
        self.assertEqual(why['proof'][0][:2], ['a.c', 11], 'the line of the call')
        self.assertEqual(why['proof'][1][:2], ['a.c', 12], 'and the line in the called function')

    def test_no_needs_every_called_function_known_and_none_through_a_pointer(self):
        d = cards(card('leaf'), card('caller', ['leaf', 'memcpy']), card('lost', ['not_in_this_build']), card('ptr', ['leaf'], indirect=True), card('above', ['lost']))
        self.assertEqual(d['a.c::leaf']['sleeps']['answer'], 'no')
        self.assertEqual(d['a.c::caller']['sleeps']['answer'], 'no')
        self.assertEqual(d['a.c::lost']['sleeps']['answer'], 'unknown')
        self.assertIn('not_in_this_build', d['a.c::lost']['sleeps']['why'])
        self.assertEqual(d['a.c::ptr']['sleeps']['answer'], 'unknown')
        self.assertIn('through a pointer', d['a.c::ptr']['sleeps']['why'])
        self.assertEqual(d['a.c::above']['sleeps']['answer'], 'unknown', 'unknown below is unknown above, never no')

    def test_two_functions_that_call_each_other_and_nothing_that_sleeps_cannot_sleep(self):
        d = cards(card('ping', ['pong']), card('pong', ['ping']))
        self.assertEqual({c['sleeps']['answer'] for c in d.values()}, {'no'})

    def test_a_return_of_a_call_takes_what_the_called_function_returns(self):
        d = cards(card('outer', ['inner'], rets=[ret(ints={-22}), ret(16, calls={'inner'})]), card('inner', rets=[ret(ints={0}), ret(17, ints={-12})]))
        r = d['a.c::outer']['returns']
        self.assertEqual(r['ints'], [-22, -12, 0])
        self.assertTrue(r['known'])
        self.assertIn('-EINVAL', r['text']); self.assertIn('-ENOMEM', r['text'])
        self.assertEqual(r['lines']['-22'], [['a.c', 15]])

    def test_a_return_that_cannot_be_followed_is_unknown_and_makes_no_rule(self):
        d = cards(card('f', ['gone'], rets=[ret(ints={0}), ret(16, calls={'gone'})]), card('g', rets=[ret(unknown=['its own argument `x`'])]))
        self.assertFalse(d['a.c::f']['returns']['known'])
        self.assertIn('what it returns', d['a.c::f']['unknown'])
        self.assertIsNone(facts.convention(d['a.c::f']))
        self.assertIsNone(facts.convention(d['a.c::g']))

    def test_a_rule_for_a_stand_in_comes_only_from_returns_that_are_all_known(self):
        d = cards(card('num', rets=[ret(ints={0}), ret(16, ints={-5})]), card('cmp', rets=[ret(bool=True)]), card('err', rets=[ret(errno=True), ret(16, ints={0})]),
                  card('p', ret='ptr', rets=[ret(addr=True), ret(16, errptr=True)]), card('q', ret='ptr', rets=[ret(null=True), ret(16, unknown=['a field of an object'])]))
        self.assertEqual(facts.convention(d['a.c::num']), dict(ints=[-5, 0], errno=False))
        self.assertEqual(facts.convention(d['a.c::cmp']), dict(ints=[0, 1], errno=False))
        self.assertEqual(facts.convention(d['a.c::err']), dict(ints=[0], errno=True))
        self.assertEqual(facts.convention(d['a.c::p']), dict(null=False, err=True, obj=True))
        self.assertIsNone(facts.convention(d['a.c::q']))


CONTRACT = dict(name='f', variant='world+calm', mood='calm', params=[], ret=dict(kind='int', bits=32, signed=True),
                world=dict(version=2, nodes=[dict(id=0, name='obj', size=16, kind='rec', hot=[], ptrs=[], fill=[])], fns=[], globals=[], consts=[], asm=[], errptr=True,
                           stubs=[dict(name='num', args=[], ret=dict(kind='int', bits=32, signed=True)), dict(name='p', args=[], ret=dict(kind='ptr', refs=[0])),
                                  dict(name='wild', args=[], ret=dict(kind='int', bits=32, signed=True)), dict(name='_printk', args=[], quiet=True, ret=dict(kind='int', bits=64, signed=True))]))
HARNESS = r'''
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define W_TAPE 12
static uint8_t tape[W_TAPE*8]; static uint32_t tp;
static uint64_t next(void){uint64_t v;memcpy(&v,tape+8*(tp++%%W_TAPE),8);return v;}
static uint64_t ans_int(int bits,int bl){uint64_t v=next();if(bl)return v&1;return bits<64?v&((1ull<<bits)-1):v;}
static char objs[2][16];
#define OB(i) (objs[i])
static void*ans_ptr(int a,int b,int err){uint64_t v=next();unsigned k=v>>56;if(a<0||k==0x7E)return 0;if(err&&k==0x7D)return (void*)(int64_t)-(int64_t)(1+(v>>8)%%133);return OB(b>=0&&(tp&1)?b:a);}
static void ev_open(const char *n){ (void)n; } static void ev_close(void){}
%s
int main(void){ uint64_t s = 88172645463325252ull;
  for (int i = 0; i < 6000; i++) {
    for (int k = 0; k < W_TAPE*8; k++) { s ^= s << 13; s ^= s >> 7; s ^= s << 17; tape[k] = (uint8_t)(s >> 24); }
    if (i %% 4 == 0) memset(tape, 0, 40);                       /* a calm input: many answers are 0 */
    if (i %% 5 == 0) tape[7] = 0x7E; if (i %% 7 == 0) tape[15] = 0x7D;   /* the tape asks for NULL, for an error pointer */
    tp = 0; %s }
  return 0; }
'''


class StandIns(unittest.TestCase):
    def setUp(self):
        d = cards(card('num', file='b.c', rets=[ret(ints={0}), ret(16, ints={-5})]), card('p', file='b.c', ret='ptr', rets=[ret(addr=True), ret(16, errptr=True)]),
                  card('wild', file='b.c', rets=[ret(unknown=['its own argument `x`'])]))
        self.corpus = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.corpus, True)
        rules = {}
        for c in d.values():      # what `facts build` writes for the helper processes
            rules.setdefault(c['name'], []).append([c['file'], facts.convention(c)])
        (self.corpus / facts.RULES).write_text(json.dumps(dict(v=facts.VERSION, rules=rules)))
        self.addCleanup(lambda: [facts._loaded.pop(k) for k in list(facts._loaded) if k.startswith(str(self.corpus))])

    def test_only_stand_ins_with_a_rule_change_and_the_contract_says_so(self):
        n = facts.narrow(self.corpus, CONTRACT, 'a.c')
        self.assertEqual(n['variant'], 'world+facts+calm')
        self.assertEqual(n['facts'], 2)
        by = {s['name']: s for s in n['world']['stubs']}
        self.assertEqual(by['num']['ret']['conv'], dict(ints=[-5, 0], errno=False))
        self.assertEqual(by['p']['ret']['conv'], dict(null=False, err=True, obj=True))
        self.assertNotIn('conv', by['wild']['ret']); self.assertNotIn('conv', by['_printk']['ret'])
        self.assertNotIn('conv', CONTRACT['world']['stubs'][0]['ret'], 'the contract handed in is not changed')

    def test_nothing_to_narrow_gives_nothing(self):
        only = dict(CONTRACT, world=dict(CONTRACT['world'], stubs=[CONTRACT['world']['stubs'][2]]))
        self.assertIsNone(facts.narrow(self.corpus, only, 'a.c'))
        self.assertIsNone(facts.narrow(self.corpus, dict(CONTRACT, world=None), 'a.c'))
        self.assertIsNone(facts.narrow(Path('/nowhere'), CONTRACT, 'a.c'), 'no cards: the engine is what it was')
        self.assertIsNone(facts.lint_card(Path('/nowhere'), 'a.c::f'), 'and the judge reads nothing')

    def test_a_function_of_the_same_name_in_the_own_file_is_not_the_one_called(self):
        self.assertEqual(facts.conventions(self.corpus, ['num'], own_file='b.c'), {})

    def test_two_functions_of_one_name_that_disagree_give_no_rule(self):
        p = self.corpus / facts.RULES
        d = json.loads(p.read_text())
        d['rules']['num'].append(['c.c', dict(ints=[0, 7], errno=False)])
        p.write_text(json.dumps(d)); facts._loaded.pop(str(p), None)
        self.assertEqual(facts.conventions(self.corpus, ['num', 'p'], 'a.c'), {'p': dict(null=False, err=True, obj=True)})

    def test_cards_made_by_another_version_are_not_used(self):
        p = self.corpus / facts.RULES
        p.write_text(json.dumps(dict(v=facts.VERSION + 1, rules=json.loads(p.read_text())['rules']))); facts._loaded.pop(str(p), None)
        self.assertEqual(facts.conventions(self.corpus, ['num'], 'a.c'), {})

    def test_a_contract_without_rules_makes_the_driver_it_always_made(self):
        from anvil import worlddrv
        w = CONTRACT['world']
        self.assertEqual(worlddrv._stub('s_0', w['stubs'][0], w), 'int32_t s_0(void){ev_open("num");ev_close();return (int32_t)ans_int(32,0);}')
        self.assertEqual(worlddrv._stub('s_1', w['stubs'][1], w), 'void* s_1(void){ev_open("p");ev_close();return ans_ptr(0,-1,1);}')

    @unittest.skipUnless(shutil.which('cc'), 'no C compiler')
    def test_the_stand_ins_answer_by_their_rule_in_two_inputs_of_three_and_anything_in_the_others(self):
        from anvil import worlddrv
        n = facts.narrow(self.corpus, CONTRACT, 'a.c')
        w = n['world']
        code = worlddrv.WILD + '\n' + '\n'.join(worlddrv._stub(f's_{i}', s, w) for i, s in enumerate(w['stubs'][:2]))
        loop = 'int wild = wild_(); int a = (int)s_0(); char *p = s_1(); printf("%d %d %ld\\n", wild, a, p ? (long)(p - (char*)objs) : 1L);'
        d = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, d, True)
        (d / 't.c').write_text(HARNESS % (code, loop))
        subprocess.run(['cc', '-O1', '-w', '-o', d / 't', d / 't.c'], check=True)
        rows = [tuple(map(int, l.split())) for l in subprocess.run([d / 't'], capture_output=True, text=True, check=True).stdout.splitlines()]
        self.assertEqual(len(rows), 6000)
        ruled = [(a, p) for wild, a, p in rows if not wild]
        anything = [(a, p) for wild, a, p in rows if wild]
        self.assertTrue(0.6 < len(ruled) / len(rows) < 0.73, len(ruled))
        self.assertEqual({a for a, _ in ruled}, {0, -5}, 'by its rule the number is one its code returns, and both come')
        self.assertTrue(all(p == 0 or p < -(1 << 40) for _, p in ruled), 'by its rule: the object (offset 0) or an error pointer, never NULL (written 1 here)')
        self.assertTrue({0} < {p for _, p in ruled}, 'and both come')
        self.assertGreater(len({a for a, _ in anything}), 500, 'in the other inputs it answers anything, as a stand-in without a rule')
        self.assertIn(1, {p for _, p in anything}, 'NULL too')

    def test_only_a_driver_with_a_rule_has_the_code_for_it(self):
        from anvil import worlddrv
        self.assertNotIn('wild_', worlddrv._stub('s_0', CONTRACT['world']['stubs'][0], CONTRACT['world']))
        n = facts.narrow(self.corpus, CONTRACT, 'a.c')
        self.assertIn('wild_()', worlddrv._stub('s_0', n['world']['stubs'][0], n['world']))


RIGHT_COPY = 'extern "C" { fn copy_from_user(a: *mut u8, b: *const u8, n: u64) -> u64; }\npub unsafe extern "C" fn f(p: *mut u8, u: *const u8) -> i32 {\n    if copy_from_user(p, u, 8) != 0 { return -14; }\n    0\n}'
WRONG_COPY = 'extern "C" { fn copy_from_user(a: *mut u8, b: *const u8, n: u64) -> u64; }\npub unsafe extern "C" fn f(p: *mut u8, u: *const u8) -> i32 {\n    copy_from_user(p, u, 8);\n    0\n}'
C_COPY = 'int f(void *p, const void *u) { if (copy_from_user(p, u, 8)) return -14; return 0; }'


def trap_card(*names):
    return dict(traps=[dict(name=n, proof=['t/q.c', 7, n + '(...)']) for n in names])


class Lint(unittest.TestCase):
    """Every check has a translation it must refuse and one it must let through; the checks that were taken out keep
    the right translations they refused, so that nobody brings them back as they were."""

    def codes(self, card_, rust, pre=''):
        return [c for c, _ in facts.lint(card_, rust, pre)]

    def test_the_result_of_a_user_copy_is_used(self):
        self.assertEqual(self.codes(trap_card('copy_from_user'), WRONG_COPY, C_COPY), ['usercopy'])
        self.assertEqual(self.codes(trap_card('copy_from_user'), RIGHT_COPY, C_COPY), [])
        self.assertEqual(self.codes(trap_card('copy_from_user'), WRONG_COPY, 'void f(void *p, const void *u) { copy_from_user(p, u, 8); }'), [], 'the C drops it too')
        self.assertEqual(self.codes(trap_card(), WRONG_COPY, C_COPY), [], 'no card says the C copies from user space: nothing to hold against it')

    def test_a_declaration_wider_than_the_c(self):
        card = dict(trap_card(), rets=dict(is_set=8, count=32, name_of=64, flush=0, less=8))
        self.assertEqual(self.codes(card, 'extern "C" { fn is_set(a: i32) -> i32; }\nunsafe fn f() -> i32 { is_set(1) }'), ['decl'], 'a bool read as 32 bits')
        self.assertEqual(self.codes(card, 'extern "C" { fn is_set(a: i32) -> bool; fn count() -> i32; fn name_of() -> *const u8; fn flush(); }'), [])
        self.assertEqual(self.codes(card, 'extern "C" { fn count() -> u64; }'), ['decl'], 'an int read as 64 bits')
        self.assertEqual(self.codes(card, 'extern "C" { fn flush() -> i32; }'), ['decl'], 'a value from a function that returns none')
        self.assertEqual(self.codes(card, 'extern "C" { fn count() -> u8; fn unknown_to_the_table() -> u64; }'), [], 'narrower is the Rust\'s own business; an unknown name refuses nothing')
        self.assertEqual(self.codes(dict(trap_card()), 'extern "C" { fn is_set(a: i32) -> i32; }'), [], 'no table: nothing to hold against it')
        # through a pointer (`amd_pmu_disable_event`, stored verified until 30 December 2026)
        self.assertEqual(self.codes(card, 'extern "C" { fn less(); }\nunsafe fn g(i: i32) -> i32 {\n    let target = less as unsafe extern "C" fn();\n'
                                          '    let t: unsafe extern "C" fn(i32) -> i32 =\n        core::mem::transmute(target as *const ());\n    t(i)\n}'), ['decl'])
        # `ctx_resched`: the call is typed rightly, another pointer type in the file returns i32. A first form refused it.
        self.assertEqual(self.codes(card, 'extern "C" { fn less(); }\nunsafe fn g(a: *const u8, o: usize) -> bool {\n    let other: unsafe extern "C" fn(*const u8) -> i32 = core::mem::transmute(o);\n'
                                          '    let f: unsafe extern "C" fn(*const u8) -> bool =\n        core::mem::transmute(less as unsafe extern "C" fn());\n    other(a); f(a)\n}'), [])

    def test_unfinished_code(self):
        self.assertEqual(self.codes(trap_card(), 'fn f() { todo!() }'), ['unfinished'])
        self.assertEqual(self.codes(trap_card(), 'fn f() { /* todo!() */ }'), [], 'a comment is no code')

    def test_assembly_that_the_compiler_may_move_or_drop(self):
        self.assertEqual(self.codes(trap_card(), 'unsafe fn f() { core::arch::asm!("cli", options(nomem, nostack)); }'), ['asm'])
        self.assertEqual(self.codes(trap_card(), 'unsafe fn f() { core::arch::asm!("cli", options(nostack)); }'), [])
        self.assertEqual(self.codes(trap_card(), 'unsafe fn f(a: u32, d: u32) { core::arch::asm!("wrmsr", in("ecx") 0x10, in("eax") a, in("edx") d, options(nomem, nostack)); }'), ['asm'])
        self.assertEqual(self.codes(trap_card(), 'unsafe fn f(port: u16, value: u16) { core::arch::asm!("out dx, ax", in("dx") port, in("ax") value, options(nomem, nostack, preserves_flags)); }'), ['asm'])
        self.assertEqual(self.codes(trap_card(), 'unsafe fn f(v: u64) { core::arch::asm!("mov %rax, %cr3", in("rax") v, options(att_syntax, nomem)); }'), ['asm'])
        # right translations of the release of 26 December that an earlier form of this check refused
        self.assertEqual(self.codes(trap_card(), 'unsafe fn f() -> u64 { let here: u64; core::arch::asm!("lea {0}, [rip]", out(reg) here, options(nomem, nostack, preserves_flags)); here }'), [],
                         '`lea` computes an address and touches nothing')
        self.assertEqual(self.codes(trap_card(), 'unsafe fn f(a: *const u8) -> u64 { let r: u64; core::arch::asm!("mov {r}, qword ptr [{a}]", r = out(reg) r, a = in(reg) a, options(nostack, readonly)); r }'), [],
                         'a plain load may say that it only reads')
        self.assertEqual(self.codes(trap_card(), 'unsafe fn f(a: *const u64, nr: u64) -> bool { let out: u8; core::arch::asm!("btq {nr}, ({addr})", "setc {out}", nr = in(reg) nr, addr = in(reg) a, out = out(reg_byte) out, options(att_syntax, nostack, readonly)); out != 0 }'), [],
                         '`{out}` and `in(reg)` are operands, not the instructions `out` and `in`')
        self.assertEqual(self.codes(trap_card(), 'unsafe fn f(x: u64) -> u64 { let r: u64; core::arch::asm!("popcnt {r}, {x}", r = out(reg) r, x = in(reg) x, options(pure, nomem, nostack)); r }'), [])

    def test_checks_that_were_taken_out_stay_out(self):
        # each of these is a right translation that a check refused on the release of 26 December
        dead = 'pub unsafe extern "C" fn f(dl_rq: *mut u8, dl_se: *mut u8, flags: i32) { let _ = (dl_rq, dl_se, flags); }'
        self.assertEqual(self.codes(trap_card('READ_ONCE'), dead, 'void f(struct dl_rq *r, struct e *s, int flags) { if (!(0)) return; state = (*(const volatile int *)&(p->__state)); }'), [],
                         'a read behind a condition that is constant in this build')
        self.assertEqual(self.codes(trap_card('IS_ERR'), 'fn h(x: i32) -> Result<u32, i32> { if x < 0 { Err(-22) } else { Ok(1) } }', 'int f(void *p) { if (IS_ERR(p)) return -22; return 0; }'), [],
                         'helpers that return a Result where the C returns ERR_PTR')
        self.assertEqual(self.codes(trap_card(), 'pub struct kernel_param { level: i8 }\npub unsafe extern "C" fn f(val: *const u8) -> i32 { 0 }', 'int f(const char *val) { return 0; }'), [],
                         'an s8 field of a struct the function\'s own text does not show')

    def test_a_check_that_breaks_refuses_nothing(self):
        was = list(facts.CHECKS)
        self.addCleanup(lambda: facts.CHECKS.__setitem__(slice(None), was))
        facts.CHECKS.append(('broken', lambda c, rust, src, pre: 1 / 0))
        self.assertEqual(self.codes(trap_card(), 'fn f() { todo!() }'), ['unfinished'])


class Stored(unittest.TestCase):
    def test_cards_are_read_one_at_a_time_and_found_by_name(self):
        d = cards(card('one'), card('two', ['one']), card('one', file='b.c'))
        blob = '\n'.join(json.dumps(c) for c in d.values()).encode()
        c = facts.Cards(blob)
        self.assertEqual(len(c), 3)
        self.assertEqual(c['a.c::two'], d['a.c::two'])
        self.assertIsNone(c.get('nope'))
        self.assertEqual(sorted(x['file'] for x in c.named('one')), ['a.c', 'b.c'])
        self.assertEqual(sorted(c), sorted(d))
        self.assertIn('## Facts about `two`', facts.render(c['a.c::two'], c))

    def test_the_judge_gets_only_the_part_of_a_card_it_reads(self):
        r = rec('fill', ['q', 'from', 'n'])
        full = facts.card(r, facts.text_facts(r, LINES), None)
        part = facts.lint_part(full)
        self.assertEqual(facts.lint(part, WRONG_COPY, C_COPY), facts.lint(full, WRONG_COPY, C_COPY))
        self.assertEqual([c for c, _ in facts.lint(part, WRONG_COPY, C_COPY)], ['usercopy'])
        self.assertLess(len(json.dumps(part)), len(json.dumps(full)) // 4)


class Card(unittest.TestCase):
    def test_the_translator_reads_every_fact_with_its_line_and_what_is_not_known(self):
        r = rec('queue_take', ['q', 'how'])
        c = facts.card(r, facts.text_facts(r, LINES, {'CONFIG_SMP': 'not set'}), dict(calls={'list_empty': [22]}, indirect=[], asm=[], rets=[ret(31, ints={-11, 0})]))
        d = {c['key']: c}
        facts.close(d)
        text = facts.render(c, d)
        for want in ('## Facts about `queue_take` (t/q.c:', 'Expects from its caller: the caller holds this lock (`&q->owner_lock`)', 'takes spinlock `spin_lock_irqsave(&q->lock)`',
                     'Returns: -EAGAIN (-11), 0', '`CONFIG_SMP` (here: not set)', '`list_first_entry` at line', 'Context (line', 'Not proven either way:'):
            self.assertIn(want, text)
        self.assertNotIn('Traceback', text)

    def test_the_traps_of_the_helpers_translated_with_it_are_on_the_card(self):
        outer = card('outer', ['inner'])
        inner = card('inner', ['deep'], file='h.h'); inner['static'] = True
        inner['traps'] = [dict(name='preempt_enable', group='preemption', note='TWO steps', proof=['h.h', 7, 'preempt_enable();'])]
        deep = card('deep', file='h.h'); deep['static'] = True
        deep['traps'] = [dict(name='do_div', group='division', note='divides in place', proof=['h.h', 9, 'do_div(n, 10);'])]
        other = card('other', file='z.c'); other['static'] = True
        other['traps'] = [dict(name='strncpy', group='text', note='no NUL', proof=['z.c', 3, 'strncpy(a, b, n);'])]
        d = {x['key']: x for x in (outer, inner, deep, other)}
        text = facts.render(outer, d)
        self.assertIn('In the helpers you translate with it', text)
        self.assertIn('in `inner` (h.h:7) `preempt_enable`: TWO steps', text)
        self.assertIn('in `deep` (h.h:9) `do_div`', text, 'a helper of a helper')
        self.assertNotIn('strncpy', text, 'a function it never calls')
        only = facts.render(outer, d, helpers=['inner'])
        self.assertIn('preempt_enable', only); self.assertNotIn('do_div', only, 'with the names the request shows, exactly those')

    def test_uneven_locking_is_said_and_never_called_balanced(self):
        r = rec('renamed', ['q'], ret='void')
        c = facts.card(r, facts.text_facts(r, LINES), None)
        self.assertEqual(c['leaves_locked']['answer'], 'unknown')
        self.assertIn('mutex: 1 taken, 0 released', c['leaves_locked']['why'])
        self.assertEqual(c['concurrent'], ['RCU read side', 'mutex', 'one access'])
        self.assertEqual(c['unwinds']['gotos'], 1)


UNIT = '''# 1 "/k/linux-7.3.8/t/x.c"
enum { ONE = 1, TWO };
struct s { int a; struct s *next; };
extern struct s table[4]; extern struct s one; extern int other(int);
static inline void *ERR_PTR(long e) { return (void *)e; }
static inline long PTR_ERR(const void *p) { return (long)p; }
static inline _Bool IS_ERR(const void *p) { return (unsigned long)p >= (unsigned long)-4095; }
int lit(int x) { if (x) return -22; return 0; }
int en(int x) { return x ? ONE : TWO; }
int var(int x) { int r = 0; if (x > 3) r = -12; else if (x) r = 5; return r; }
int dirty(int x) { int r = 0; other((long)&r); return r; }
int cmp(int a, int b) { return a < b; }
int through(int x) { if (x) return other(x); return -1; }
struct s *addr(int i) { if (i) return &table[i & 3]; return &one; }
struct s *maybe(struct s *p) { if (!p) return ((void *)0); return ERR_PTR(-12); }
struct s *arrow(struct s *p) { return &p->next[1]; }
long perr(void *p) { if (IS_ERR(p)) return PTR_ERR(p); return 0; }
unsigned long big(int x) { if (x) return -4; return 7; }
int param(int x) { return x; }
int incr(int x) { int r = 1; r += x; return r; }
int chain(int x) { int a = -5; int b = a; if (x) b = 9; return b; }
unsigned char narrow(int x) { return -1; }
int viaptr(int (*f)(int), int x) { return f(x); }
static inline void unlock_it(int **p) { other(**p); }
int guarded(int *lock) { int *scope __attribute__((__cleanup__(unlock_it))) = lock; return 0; }
'''


@unittest.skipUnless(PARSER, 'needs libclang and Python 3.14')
class Tree(unittest.TestCase):
    """What a function can return, read by the compiler's parser from a unit after preprocessing."""

    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp()); (cls.dir / 'i').mkdir()
        cls.addClassCleanup(shutil.rmtree, cls.dir, True)
        h = hashlib.sha256(UNIT.encode()).hexdigest()
        (cls.dir / 'i' / (h + '.i.zst')).write_bytes(zstd.compress(UNIT.encode()))
        want = {}
        for i, l in enumerate(UNIT.split('\n')[1:]):
            m = re.match(r'(?:static inline )?[\w ]+?\**(\w+)\(', l)
            if m and '{' in l:
                want[('t/x.c', m.group(1), i + 1)] = m.group(1)
        cls.got = facts.ast_unit(cls.dir, dict(i=h, flags=['-std=gnu11'], obj='t/x.o', source='t/x.c'), want)

    def all(self, name):
        s = facts._empty()
        for _, v in self.got[name]['rets']:
            facts._merge(s, dict(v, ints=set(v['ints']), calls=set(v['calls'])))
        return s

    def test_numbers_enumerators_and_what_a_local_is_ever_given(self):
        self.assertEqual(self.all('lit')['ints'], {-22, 0})
        self.assertEqual(self.all('en')['ints'], {1, 2})
        self.assertEqual(self.all('var')['ints'], {-12, 0, 5})
        self.assertEqual(self.all('chain')['ints'], {-5, 9})
        self.assertEqual(self.all('big')['ints'], {2 ** 64 - 4, 7}, 'in the return type: an unsigned long')
        self.assertEqual(self.all('narrow')['ints'], {255})
        for n in ('lit', 'en', 'var', 'chain'):
            self.assertEqual(self.all(n)['unknown'], [])

    def test_a_local_changed_in_place_or_through_its_address_is_unknown(self):
        for n in ('dirty', 'incr', 'param', 'viaptr', 'arrow'):
            self.assertTrue(self.all(n)['unknown'], n)
            self.assertFalse(self.all(n)['ints'], n)

    def test_pointers_null_error_pointer_and_real_address(self):
        self.assertTrue(self.all('addr')['addr']); self.assertFalse(self.all('addr')['null']); self.assertEqual(self.all('addr')['unknown'], [])
        m = self.all('maybe')
        self.assertTrue(m['null'] and m['errptr'] and not m['addr'] and not m['unknown'])
        p = self.all('perr')
        self.assertTrue(p['errno']); self.assertEqual(p['ints'], {0})

    def test_comparisons_calls_and_the_line_of_each_return(self):
        self.assertTrue(self.all('cmp')['bool'])
        t = self.all('through')
        self.assertEqual(t['calls'], {'other'}); self.assertEqual(t['ints'], {-1})
        self.assertEqual(self.got['through']['calls'], {'other': [12]})
        self.assertEqual([w for w, _ in self.got['lit']['rets']], [7, 7])
        self.assertEqual(self.got['viaptr']['indirect'], [22])

    def test_the_function_a_guard_runs_at_the_end_of_its_scope_counts_as_called(self):
        self.assertEqual(self.got['guarded']['calls'], {'unlock_it': [24]}, 'no call in the tree: the cleanup attribute names it')
        self.assertEqual(self.got['unlock_it']['calls'], {'other': [23]})


@unittest.skipUnless((OUT / 'corpus/lab/census.jsonl.zst').exists() and PARSER, 'no lab corpus on this machine')
class Guards(unittest.TestCase):
    """What the translator is shown (context.py) for a function that uses guard(): the cleanup function too."""

    @classmethod
    def setUpClass(cls):
        from anvil import census
        cls.corpus = OUT / 'corpus/lab'
        cls.fns = {f['key']: f for f in census.load(cls.corpus)}
        cls.rows = {}
        with open(cls.corpus / 'tu.jsonl') as fh:
            for l in fh:
                r = json.loads(l); cls.rows[r['obj']] = r

    def shown(self, key):
        from anvil import context
        rec = self.fns[key]
        return context.gather(self.corpus, self.rows[rec['tu']], rec)

    def test_the_function_that_runs_when_a_guard_ends_is_shown_whole(self):
        c = self.shown('kernel/sched/core.c::migrate_enable')      # translated with a bare decrement by every model, 28 December
        self.assertIn('class_preempt_destructor', c['helpers'])
        self.assertIn('void class_preempt_destructor(class_preempt_t *_T) {', c['deps'])
        self.assertIn('call preempt_schedule_thunk', c['deps'], 'preempt_enable() as this build compiles it: lower the count, call the scheduler at zero')

    def test_a_system_call_shows_the_helpers_under_its_two_wrappers(self):
        c = self.shown('fs/namespace.c::__x64_sys_statmount')      # translated without entering the RCU read side
        self.assertIn('class_rcu_destructor', c['helpers'])
        self.assertIn('__rcu_read_lock', c['helpers'], 'six calls down: a bare prototype until 0.6.7')

    def test_a_function_without_guards_is_shown_as_before(self):
        c = self.shown('lib/math/int_pow.c::int_pow')
        self.assertEqual((c['helpers'], c['externs']), ([], []))


@unittest.skipUnless(HAVE, 'no fact cards for the lab corpus on this machine (anvil/bin/anvil facts build)')
class Lab(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cards = facts.load(OUT / 'corpus/lab')

    def test_a_function_that_copies_from_user_space_may_sleep_and_returns_error_pointers(self):
        c = self.cards['mm/util.c::memdup_user']
        self.assertEqual(c['sleeps']['answer'], 'yes')
        self.assertTrue(c['returns']['errptr'])
        self.assertEqual(c['doc']['kind'], 'kernel-doc')
        self.assertIn('ERR_PTR', c['doc']['sections']['Return'][0])
        self.assertIn('copy_from_user', [t['name'] for t in c['traps']])

    def test_every_card_has_every_answer_and_every_proof_is_a_file_and_a_line(self):
        for k, c in list(self.cards.items())[::97]:
            for a in (c['sleeps'], c['leaves_locked']):
                self.assertIn(a['answer'], ('yes', 'no', 'unknown'), k)
                for p in a['proof']:
                    self.assertTrue(isinstance(p[0], str) and isinstance(p[1], int), (k, p))
            self.assertIn('known', c['returns'], k)
            self.assertIsInstance(facts.render(c, self.cards), str)

    def test_no_card_says_no_while_something_it_calls_says_yes(self):
        by = {}
        for c in self.cards.values():
            by.setdefault(c['name'], []).append(c)
        for c in self.cards.values():
            if c['sleeps']['answer'] != 'no':
                continue
            for n in c['calls']:
                same = [x for x in by.get(n, []) if x['file'] == c['file']] or by.get(n, [])
                self.assertFalse(same and all(x['sleeps']['answer'] == 'yes' for x in same), (c['key'], n))


if __name__ == '__main__':
    unittest.main(verbosity=1)
