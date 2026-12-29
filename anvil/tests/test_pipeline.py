# SPDX-License-Identifier: GPL-2.0-only
"""End to end on real kernel functions with recorded translator answers.

Needs the `lab` corpus (anvil/bin/corpus lab; anvil census lab; anvil srcpack lab). State goes to a temporary folder;
the corpus and object cache are only read. No model is called."""
import json, os, sys, tempfile, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = Path(os.environ.get('ANVIL_OUT', ROOT / 'out/anvil'))
HAVE = (OUT / 'corpus/lab/census.jsonl.zst').exists()


@unittest.skipUnless(HAVE, 'no lab corpus on this machine')
class PipelineTests(unittest.TestCase):
    def run_pipeline(self, keys, providers=None, routes=None):
        from anvil.store import Store
        from anvil.pipeline import Pipeline, load_config
        from anvil import translate
        self.tmp = tempfile.TemporaryDirectory()
        os.environ['ANVIL_SCRATCH'] = self.tmp.name
        store = Store(Path(self.tmp.name) / 'state')
        cfg = load_config('/nonexistent')
        cfg.update(routes=routes or [dict(provider='replay', model='', attempts=3)], workers=4)
        pipe = Pipeline(OUT, store, cfg, providers=providers or {'replay': translate.Replay(Path(__file__).parent / 'replay')})
        for k in keys:
            store.add(k, 'new')
        eng = pipe.engine()
        for _ in range(8):
            eng.run(until_idle=True, horizon=5)
            if all(s in ('verified', 'exhausted', 'unsupported') for s in store.counts()):
                break
            time.sleep(1)
        return store

    def again(self, store, routes, providers=None):
        """The same state folder under another config, as after the owner edited config.json."""
        from anvil.pipeline import Pipeline, load_config
        from anvil import translate
        cfg = load_config('/nonexistent')
        cfg.update(routes=routes, workers=4)
        eng = Pipeline(OUT, store, cfg, providers=providers or {'replay': translate.Replay(Path(__file__).parent / 'replay')}).engine()
        for _ in range(8):
            eng.run(until_idle=True, horizon=5)
            if all(s in ('verified', 'weak', 'exhausted', 'unsupported') for s in store.counts()):
                break
            time.sleep(1)
        return store

    def tearDown(self):
        self.tmp.cleanup()

    def test_repair_exhaust_and_unsupported(self):
        store = self.run_pipeline(['lib/string.c::strnlen', 'lib/math/int_pow.c::int_pow', 'lib/string.c::strcmp', 'lib/string.c::strlcat',
                                   'lib/math/gcd.c::gcd', 'lib/string.c::no_such_function'])
        get = lambda k: store.item(k)
        a = get('lib/string.c::strnlen')
        self.assertEqual(a['state'], 'verified'); self.assertEqual(a['data']['result']['attempt'], 2, 'the off-by-one first answer was rejected and repaired')
        self.assertEqual(a['data']['history'][0]['stage'], 'behaviour')
        b = get('lib/math/int_pow.c::int_pow')
        self.assertEqual(b['state'], 'verified'); self.assertEqual(b['data']['result']['attempts_total'], 1)
        self.assertGreater(b['data']['result']['killed'], 0, 'the tests rejected damaged copies')
        c = get('lib/string.c::strcmp')
        self.assertEqual(c['state'], 'exhausted', 'a translation that is always wrong is never accepted'); self.assertEqual(len(c['data']['history']), 3)
        d = get('lib/string.c::strlcat')
        self.assertEqual(d['state'], 'verified'); self.assertEqual(d['data']['history'][0]['stage'], 'reply', 'a reply without code costs one attempt, nothing else')
        self.assertTrue(d['data']['result']['can_panic'], 'BUG_ON became a panic and the oracle demanded it')
        g = get('lib/math/gcd.c::gcd')      # reads a kernel variable: until 0.5.0 that was unsupported, now it gets a world (test_world.py)
        self.assertEqual(g['state'], 'exhausted'); self.assertEqual({h['stage'] for h in g['data']['history']}, {'reply'}, 'no recorded answer for it')
        self.assertTrue(store.get_json(g['data']['oracle'])['contract'].get('world'))
        self.assertEqual(get('lib/string.c::no_such_function')['state'], 'unsupported')
        self.assertFalse([f for f in store.faults() if f['cls'] == 'bug'], store.faults())

    def test_record_arguments(self):
        """A function taking structures by pointer: layout from the compiler, list pointers set up, every field compared."""
        store = self.run_pipeline(['kernel/signal.c::sigqueue_dequeue_pending', 'lib/list_sort.c::list_sort'])
        a = store.item('kernel/signal.c::sigqueue_dequeue_pending')
        # 0.2.0 made only empty lists: list_splice_init never spliced, one distinct output for 3,000 inputs, and leaving
        # the splice out went unnoticed. Lists now have entries.
        self.assertEqual(a['state'], 'verified', a.get('reason'))
        self.assertGreater(a['data']['stats']['distinct_outputs'], 10)
        o = store.get_json(a['data']['oracle'])
        recs = [p for p in o['contract']['params'] if p['role'] == 'rec']
        self.assertEqual([p['size'] for p in recs], [24, 16]); self.assertTrue(all(s['mode'] != 'null' for p in recs for s in p['ptrs']))
        self.assertGreater(a['data']['result']['killed'], 0)
        self.assertTrue(any(p['lists'] for p in recs), 'the C runs cleanly on lists with entries')
        from anvil import check
        from anvil.pipeline import Pipeline, load_config
        pipe = Pipeline(OUT, store, load_config('/nonexistent')); good = store.get(a['data']['result']['rust']).decode()
        broken = good.replace('    list_splice_init(&mut (*queue).list, head);\n', '')
        self.assertNotEqual(broken, good)
        v = check.check(o, pipe.units, pipe.fns[a['key']], broken, Path(self.tmp.name) / 'broken')
        self.assertEqual((v['verdict'], v['stage']), ('fail', 'behaviour'), 'a translation that never splices is rejected')
        b = store.item('lib/list_sort.c::list_sort')
        self.assertEqual(b['state'], 'exhausted', 'a function pointer argument is supported since 0.5.0; there is no recorded answer')
        self.assertEqual(next(p['role'] for p in store.get_json(b['data']['oracle'])['contract']['params'] if p['name'] == 'cmp'), 'fn')
        self.assertFalse([f for f in store.faults() if f['cls'] == 'bug'], store.faults())

    def test_dead_helper_code_is_not_a_weak_result(self):
        """Rule 7 asks for every static helper. In a kernel without KASAN and KCSAN the hooks of an instrumented atomic do
        nothing, so most single edits of an honest translation change nothing either. Such a copy is the same program and
        is not counted; the copy that changes the OR is counted, and the tests reject it. A wrong OR never gets that far."""
        key = 'include/linux/atomic/atomic-instrumented.h::atomic_long_or'
        store = self.run_pipeline([key])
        it = store.item(key)
        self.assertEqual(it['state'], 'verified', it.get('reason'))
        r = it['data']['result']
        self.assertEqual(r['attempt'], 2, 'AND instead of OR was rejected first'); self.assertEqual(it['data']['history'][0]['stage'], 'behaviour')
        self.assertGreaterEqual(r['equivalent'], 8, 'edits inside the hooks are the same program as the translation')
        self.assertGreaterEqual(r['mutants'], 1); self.assertEqual(r['killed'], r['mutants'], 'the damaged OR was rejected')
        self.assertFalse([f for f in store.faults() if f['cls'] == 'bug'], store.faults())

    def test_blind_tests_are_still_weak(self):
        """The other direction. When no input counts, nothing can be rejected: every damaged copy that is a different
        program must still be tried and must still survive, and the result must not be called strong."""
        from unittest import mock
        from anvil import check, oracle as oracles
        from anvil.pipeline import Pipeline, load_config
        from anvil.store import Store
        self.tmp = tempfile.TemporaryDirectory(); work = Path(self.tmp.name)
        pipe = Pipeline(OUT, Store(work / 'state'), load_config('/nonexistent'))
        rec = pipe.fns['lib/math/int_pow.c::int_pow']
        o = oracles.build(rec, pipe.units, work / 'oracle', pipe.fn_text(rec))
        blind = dict(o, tune_expected=['~'] * len(o['tune']), held_expected=['~'] * len(o['held']))
        src = (Path(__file__).parent / 'replay' / 'int_pow.rs').read_text()
        with mock.patch.object(check, 'augment', lambda *a, **k: None), mock.patch.object(check, 'reach', lambda *a, **k: None), mock.patch.object(check, 'across', lambda *a, **k: None):     # extra inputs would cure the blindness
            v = check.check(blind, pipe.units, rec, src, work / 'check')
        self.assertTrue(v.passed)
        s = v['stats']
        self.assertEqual((s['mutants'], s['killed'], s['strong']), (8, 0, False), s)

    def test_recheck_keeps_who_wrote_it(self):
        """A recheck judges the stored Rust again. It must not credit the translation to whichever model the routes name today."""
        from anvil import commands
        key = 'lib/math/int_pow.c::int_pow'
        store = self.run_pipeline([key], routes=[dict(provider='replay', model='sonnet', attempts=3)])
        before = store.item(key)['data']['result']
        self.assertEqual((before['provider'], before['model']), ('replay', 'sonnet'))
        self.assertEqual(commands.recheck(store), 1)
        self.assertEqual(store.item(key)['state'], 'check')
        self.again(store, routes=[dict(provider='replay', model='fable', attempts=3)])
        it = store.item(key); after = it['data']['result']
        self.assertEqual(it['state'], 'verified')
        self.assertEqual((after['provider'], after['model'], after['rust']), ('replay', 'sonnet', before['rust']))

    def test_recheck_when_the_route_it_came_from_is_gone(self):
        """Accepted on the second route; the config now has one. The stored result must be judged, not parked as a bug."""
        from anvil import commands, translate
        key = 'lib/math/int_pow.c::int_pow'
        nothing = tempfile.TemporaryDirectory(); self.addCleanup(nothing.cleanup)
        good = translate.Replay(Path(__file__).parent / 'replay')
        store = self.run_pipeline([key], providers={'ollama': translate.Replay(nothing.name), 'replay': good},
                                  routes=[dict(provider='ollama', model='tiny', attempts=1), dict(provider='replay', model='sonnet', attempts=3)])
        self.assertEqual(store.item(key)['data']['result']['route'], 1)
        commands.recheck(store)
        self.again(store, routes=[dict(provider='replay', model='sonnet', attempts=3)])
        it = store.item(key)
        self.assertEqual(it['state'], 'verified', it['reason'])
        self.assertEqual((it['data']['result']['provider'], it['data']['result']['model']), ('replay', 'sonnet'))
        self.assertFalse([f for f in store.faults() if f['cls'] == 'bug'], store.faults())

    def test_recheck_of_a_result_that_no_longer_passes(self):
        """The checker got stricter, or the stored Rust was never right: the item goes back to a translator that exists
        today, with the reason, and the next answer is credited to that translator."""
        from anvil import commands, translate
        key = 'lib/math/int_pow.c::int_pow'
        nothing = tempfile.TemporaryDirectory(); self.addCleanup(nothing.cleanup)
        good = translate.Replay(Path(__file__).parent / 'replay')
        store = self.run_pipeline([key], providers={'ollama': translate.Replay(nothing.name), 'replay': good},
                                  routes=[dict(provider='ollama', model='tiny', attempts=1), dict(provider='replay', model='sonnet', attempts=3)])
        it = store.item(key)
        wrong = store.put(store.get(it['data']['result']['rust']).decode().replace('wrapping_mul(base);\n        }', 'wrapping_add(base);\n        }'))
        self.assertNotEqual(wrong, it['data']['result']['rust'])
        store.move(key, 'verified', data=dict(it['data'], result=dict(it['data']['result'], rust=wrong)))
        commands.recheck(store)
        self.again(store, routes=[dict(provider='replay', model='fable', attempts=3)])
        it = store.item(key)
        self.assertEqual(it['state'], 'verified', it['reason'])
        self.assertEqual(it['data']['history'][-1]['stage'], 'behaviour', 'the stored Rust was rejected')
        self.assertEqual((it['data']['result']['provider'], it['data']['result']['model']), ('replay', 'fable'))
        self.assertFalse([f for f in store.faults() if f['cls'] == 'bug'], store.faults())

    def test_rebuild_judges_the_stored_rust_on_new_inputs(self):
        """An oracle from before unaligned buffers accepted a wrong memchr_inv. `recheck --rebuild` finds it out without a
        model call, keeps who wrote a good one, and leaves oracles alone that are up to date."""
        from anvil import commands, contract
        from unittest import mock
        key, plain = 'lib/string.c::memchr_inv', 'lib/math/int_pow.c::int_pow'
        real = contract._candidates
        def old(rec):
            return [dict(c, params=[{k: v for k, v in p.items() if k != 'shift'} for p in c['params']]) for c in real(rec)]
        with mock.patch.object(contract, '_candidates', old), mock.patch.object(contract, 'INPUTS', 1):
            store = self.run_pipeline([key, plain], routes=[dict(provider='replay', model='sonnet', attempts=1)])
        self.assertEqual(store.item(key)['state'], 'verified', 'the old inputs miss it')
        self.assertEqual(commands.recheck(store, fresh=commands.outdated), 2)
        self.assertEqual((store.item(key)['state'], store.item(plain)['state']), ('new', 'new'))
        self.again(store, routes=[dict(provider='replay', model='fable', attempts=1)])
        self.assertEqual(store.item(key)['state'], 'exhausted')
        r = store.item(plain)['data']['result']
        self.assertEqual((store.item(plain)['state'], r['model']), ('verified', 'sonnet'))
        self.assertEqual(commands.recheck(store, fresh=commands.outdated, only_fresh=True), 0, 'up to date, and only outdated ones were asked for')
        self.assertEqual(store.item(plain)['state'], 'verified')
        commands.recheck(store, fresh=commands.outdated)
        self.assertEqual(store.item(plain)['state'], 'check', 'up to date: only judged again')
        self.assertFalse([f for f in store.faults() if f['cls'] == 'bug'], store.faults())

    def test_a_kernel_function_with_two_underscores_can_be_called(self):
        """0.2.0 took every `__name` for a compiler runtime symbol, so a translation calling __dma_sync_sg_for_cpu never
        linked, whoever wrote it. After the fix the stored answer is judged again without a model."""
        from anvil import commands
        key = 'include/linux/dma-mapping.h::dma_sync_sg_for_cpu'
        store = self.run_pipeline([key])
        it = store.item(key)
        self.assertIn(it['state'], ('verified', 'weak'), it.get('reason'))
        store.move(key, 'exhausted', data=dict({k: it['data'][k] for k in ('oracle', 'stats', 'routes_id')}, cand=it['data']['result']['rust'], route=0, attempt=3))
        self.assertEqual(commands.recheck(store, states=('exhausted',)), 1)
        self.again(store, routes=[dict(provider='replay', model='', attempts=3)])
        self.assertIn(store.item(key)['state'], ('verified', 'weak'))

    def test_the_same_translation_always_gets_the_same_verdict(self):
        """cpumask_test_cpu is `bt` with a memory operand: for a large bit number it reads far outside the mask, and the
        sanitizer cannot see that. 0.2.0 compared whatever lay in the heap: 2 to 4 of 1,519 inputs differed, others on
        every run, and the function was called untranslatable. Such an input must not count, and a wrong bit still must."""
        from anvil import check
        from anvil.pipeline import Pipeline, load_config
        key = 'include/linux/cpumask.h::cpumask_test_cpu'
        store = self.run_pipeline([key])
        it = store.item(key)
        self.assertEqual((it['state'], it['data']['result']['attempt']), ('verified', 1), it.get('reason'))
        pipe = Pipeline(OUT, store, load_config('/nonexistent')); o = store.get_json(it['data']['oracle'])
        src = store.get(it['data']['result']['rust']).decode()
        seen = [check.check(o, pipe.units, pipe.fns[key], src, Path(self.tmp.name) / f'again{i}') for i in range(4)]
        self.assertTrue(all(v.passed for v in seen)); self.assertEqual(len({json.dumps(v['stats'], sort_keys=True) for v in seen}), 1)
        # an oracle from 0.2.0 holds answers read from the heap: the C takes them back
        stale = [i for i, e in enumerate(o['tune_expected']) if e != '~'][:3]
        old = dict(o, tune_expected=[('7' if i in stale else e) for i, e in enumerate(o['tune_expected'])])
        v = check.check(old, pipe.units, pipe.fns[key], src, Path(self.tmp.name) / 'stale')
        self.assertTrue(v.passed); self.assertEqual(v['stats']['unstable'], 3)
        gone = dict(o, tune_expected=['7' if e != '~' else e for e in o['tune_expected']], held_expected=['7' if e != '~' else e for e in o['held_expected']])
        self.assertFalse(check.check(gone, pipe.units, pipe.fns[key], src, Path(self.tmp.name) / 'gone')['stats']['strong'], 'nothing left to judge by')

    def test_bits_outside_a_bitmap_do_not_count(self):
        """`bt` on a one-word mask on the stack: bit 64 and up, or below 0, is whatever the compiler put beside it. Up to
        0.3.0 that was expected of the Rust as well: the plain answer was refused and one that carried a made-up copy of the
        C's stack frame was verified. The kernel's own KASAN hook names the word, so the sanitized build now sees it."""
        key = 'include/linux/mm.h::vma_test_atomic_flag'
        it = self.run_pipeline([key]).item(key)
        self.assertEqual((it['state'], it['data']['result']['attempt']), ('verified', 1), it.get('reason'))

    def test_the_prompt_names_functions_reached_through_a_helper(self):
        """is_x86_event lives in another file and is called by an inline helper. The prompt showed its prototype and said
        'call no external functions', so every model had to guess what it does."""
        from anvil import translate
        asked = []

        class Listening(translate.Replay):
            def ask(self, prompt, model, meta):
                asked.append(prompt)
                return super().ask(prompt, model, meta)
        # The header is read by four units; in arch/x86/events/core.o is_x86_event is the unit's own function, in the intel
        # unit it comes from another file, and that is the case this test is about. Until 29 Dec 2026 each unit's reading
        # was a function of its own (intel/../perf_event.h::...); now the census is told which unit stands for it.
        key = 'arch/x86/events/perf_event.h::is_pebs_counter_event_group'
        from unittest import mock
        from anvil import census
        with mock.patch.object(census, 'chosen', lambda corpus: {key: 'arch/x86/events/intel/../perf_event.h::is_pebs_counter_event_group'}):
            it = self.run_pipeline([key], providers={'replay': Listening(Path(__file__).parent / 'replay')}).item(key)
        self.assertRegex(asked[0], r'You may call these kernel functions[^\n]*: is_x86_event\.')
        self.assertIn('return is_x86_event(leader) ?', asked[0], 'the helper itself, although struct perf_event fills the allowance')
        self.assertIn('PERF_X86_EVENT_PEBS_CNTR = 0x0000080', asked[0], 'its enum, whole since 0.6.0')
        # 0.6.0: the facts of the build come with the request (the replay provider gets no folder: it cannot look)
        self.assertRegex(asked[0], r'## What the C original answers \(\d+ of the \d+ visible test inputs\)\n[^\n]*\n```\ninput 1:\n')
        self.assertIn('## The C original as compiled for these tests', asked[0])
        self.assertIn('<is_pebs_counter_event_group>:', asked[0])
        self.assertNotIn('A folder of facts', asked[0])
        self.assertIn(it['state'], ('verified', 'weak'), it.get('reason')); self.assertEqual(len(asked), 1)

    def test_a_function_that_refuses_only_tiny_inputs_is_supported(self):
        """kmalloc_size_roundup needs a live cache for sizes up to 8 KiB and computes the rest. The quick look used the
        first 48 inputs, which are all tiny, and gave up on it. Since 0.5.0 the cache table (fixed after boot) is an input too."""
        from anvil import pool, census, oracle
        units = oracle.Units(OUT / 'corpus/lab', OUT / 'objcache'); key = 'mm/slab_common.c::kmalloc_size_roundup'
        rec = next(f for f in census.load(OUT / 'corpus/lab') if f['key'] == key)
        self.tmp = tempfile.TemporaryDirectory()
        o = pool.Here(units)('oracle', rec, Path(self.tmp.name) / 'w', key)
        self.assertIn('kmalloc_caches', [n['name'] for n in o['contract']['world']['nodes']])
        self.assertGreater(o['stats']['tune_valid'], 700)

    def test_inputs_that_values_alone_never_make(self):
        """Random data is no zstd frame and no 'skippable frame' magic number: libFuzzer finds both. And a tree root that is
        never NULL leaves half of __genradix_ptr untested: other pointer shapes reach it. Both were weak up to 0.3.3."""
        frame, tree = 'lib/zstd/decompress/zstd_decompress.c::ZSTD_isFrame', 'lib/generic-radix-tree.c::__genradix_ptr'
        store = self.run_pipeline([frame, tree])
        a, b = store.item(frame), store.item(tree)
        self.assertEqual((a['state'], b['state']), ('verified', 'verified'), (a['reason'], b['reason']))
        self.assertGreater(a['data']['result']['fuzzed'], 0); self.assertGreater(b['data']['result']['shaped'], 0)

    def test_a_translation_that_searches_for_a_field_is_refused(self):
        """struct net is too large to show and its field list was cut, so the model never saw where ipv4.rt_genid sits. Its
        answer looks for an empty list in the record and counts back 36 bytes. 0.4.0 called that verified. The prompt now
        gives the compiler's offset of every field the code names, and every function has to pass other pointer shapes."""
        from anvil import translate
        asked = []

        class Listening(translate.Replay):
            def ask(self, prompt, model, meta):
                asked.append(prompt)
                return super().ask(prompt, model, meta)
        key = 'include/net/net_namespace.h::rt_genid_ipv4'
        it = self.run_pipeline([key], providers={'replay': Listening(Path(__file__).parent / 'replay')}).item(key)
        self.assertEqual(it['state'], 'exhausted'); self.assertEqual({h['stage'] for h in it['data']['history']}, {'behaviour'})
        self.assertIn('`struct netns_ipv4`: `rt_genid` 572', asked[0]); self.assertIn('`struct net`: `ipv4` 640', asked[0])

    def test_recheck_can_be_narrowed(self):
        from anvil import commands
        a, b = 'lib/math/int_pow.c::int_pow', 'include/linux/atomic/atomic-instrumented.h::atomic_long_or'
        store = self.run_pipeline([a, b])
        self.assertEqual(commands.recheck(store, states=('weak',)), 0)
        self.assertEqual(commands.recheck(store, match='atomic_long'), 1)
        self.assertEqual((store.item(a)['state'], store.item(b)['state']), ('verified', 'check'))

    def test_out_of_attempts_costs_one_round_per_route_list(self):
        """Running out of attempts is final until the routes or the prompt change, however the item got there: queued
        before the owner edited the routes, or sent back with `anvil retry`."""
        from anvil import commands, translate
        from anvil.engine import PARKED
        from anvil.pipeline import Pipeline, load_config
        from anvil.store import Store
        real = translate.Replay(Path(__file__).parent / 'replay')
        asked = []

        class Counting:
            def ask(self, prompt, model, meta):
                asked.append(model)
                return real.ask(prompt, model, meta)
        key = 'lib/string.c::strcmp'                      # its recorded answer is always wrong
        sonnet, fable = [dict(provider='replay', model='sonnet', attempts=3)], [dict(provider='replay', model='fable', attempts=3)]
        self.tmp = tempfile.TemporaryDirectory(); os.environ['ANVIL_SCRATCH'] = self.tmp.name
        store = Store(Path(self.tmp.name) / 'state'); store.add(key, 'new')
        cfg = load_config('/nonexistent'); cfg.update(routes=sonnet, workers=2)
        eng = Pipeline(OUT, store, cfg, providers={'replay': Counting()}).engine()
        eng.stages = {k: v for k, v in eng.stages.items() if k in ('new', PARKED)}       # `anvil run --only new`: it waits for a translator
        eng.run(until_idle=True, horizon=5)
        self.assertEqual((store.item(key)['state'], asked), ('translate:replay', []))
        # the owner edits the routes while it waits
        self.again(store, fable, providers={'replay': Counting()})
        self.assertEqual((store.item(key)['state'], asked), ('exhausted', ['fable'] * 3))
        self.again(store, fable, providers={'replay': Counting()})
        self.assertEqual(asked, ['fable'] * 3, 'the same routes are not a new chance')
        # the owner sends it back by hand
        cfg = load_config('/nonexistent'); cfg.update(routes=fable)
        self.assertEqual(commands.retry(store, cfg, ['exhausted']), 1)
        self.again(store, fable, providers={'replay': Counting()})
        self.assertEqual((store.item(key)['state'], len(asked)), ('exhausted', 6))
        self.again(store, fable, providers={'replay': Counting()})
        self.assertEqual(len(asked), 6, 'one retry is one round')
        # new routes are a new chance, once
        self.again(store, sonnet, providers={'replay': Counting()})
        self.again(store, sonnet, providers={'replay': Counting()})
        self.assertEqual(asked[6:], ['sonnet'] * 3)
        # and going back to routes it already ran out on is not
        self.again(store, fable, providers={'replay': Counting()})
        self.assertEqual(len(asked), 9)

    def test_no_yes_after_three_attempts_climbs_the_ladder(self):
        """Owner rule of 26 December 2026: three refusals by one model and the next model up is asked. A function that
        already ran out on the lowest rung starts on the next one when the ladder is added."""
        from anvil import translate
        from anvil.pipeline import Pipeline, load_config
        from anvil.store import Store
        real = translate.Replay(Path(__file__).parent / 'replay')
        asked = []

        class Counting:
            def ask(self, prompt, model, meta):
                asked.append(model)
                return real.ask(prompt, model, meta)
        key = 'lib/string.c::strcmp'                      # its recorded answer is always wrong
        rung = lambda m: dict(provider='replay', model=m, attempts=3)
        ladder = [rung('sonnet'), rung('opus'), rung('fable')]
        store = self.run_pipeline([key], providers={'replay': Counting()}, routes=ladder)
        it = store.item(key)
        self.assertEqual((it['state'], asked), ('exhausted', ['sonnet'] * 3 + ['opus'] * 3 + ['fable'] * 3))
        self.assertEqual([h['route'] for h in it['data']['history']], [0] * 3 + [1] * 3 + [2] * 3)
        self.again(store, ladder, providers={'replay': Counting()})
        self.assertEqual(len(asked), 9, 'the same ladder is not a new chance')
        # ran out on Sonnet alone, as the 161 of the lab did; then the owner adds the ladder
        del asked[:]
        store = self.run_pipeline([key], providers={'replay': Counting()}, routes=[rung('sonnet')])
        self.assertEqual((store.item(key)['state'], asked), ('exhausted', ['sonnet'] * 3))
        self.again(store, ladder, providers={'replay': Counting()})
        self.assertEqual((store.item(key)['state'], asked[3:]), ('exhausted', ['opus'] * 3 + ['fable'] * 3), 'Sonnet is not asked again')
        # a rung it never reached is a new chance although the rest of the list is old
        self.again(store, [rung('sonnet'), rung('fable'), rung('haiku')], providers={'replay': Counting()})
        self.assertEqual(asked[9:], ['haiku'] * 3)

    def test_export_never_leaves_its_folder(self):
        from anvil import commands
        from unittest import mock
        import argparse
        store = self.run_pipeline(['lib/math/int_pow.c::int_pow'])
        d = store.item('lib/math/int_pow.c::int_pow')['data']
        outside = Path(self.tmp.name) / 'outside.h'
        store.add(f'{outside}::int_pow', 'new'); store.move(f'{outside}::int_pow', 'verified', data=d)
        dest = Path(self.tmp.name) / 'export'
        with mock.patch.object(commands, '_store', lambda: store):
            commands.cmd_export(argparse.Namespace(dest=str(dest), weak=False))
        self.assertFalse(outside.exists())
        self.assertEqual(len(list(dest.rglob('int_pow.rs'))), 2)

    def test_only_the_last_rung_may_do_research(self):
        """Owner rule of 27 December 2026: Fable with web search and page fetch is the last step of the ladder. Only that
        rung is told so, it learns what the checker said last, and the client gets the two web tools and nothing else."""
        from anvil import translate
        real = translate.Replay(Path(__file__).parent / 'replay')
        asked = []

        class Counting:
            def ask(self, prompt, model, meta):
                asked.append((model, meta['research'], 'Research is allowed' in prompt, 'What the checker said to earlier answers' in prompt))
                return real.ask(prompt, model, meta)
        key = 'lib/string.c::strcmp'                      # its recorded answer is always wrong
        ladder = [dict(provider='replay', model='sonnet', attempts=1), dict(provider='replay', model='fable', attempts=1),
                  dict(provider='replay', model='fable', attempts=2, research=True)]
        store = self.run_pipeline([key], providers={'replay': Counting()}, routes=ladder)
        # 0.6.0: every rung after the first learns what the checker said before (the words, never the refused code)
        self.assertEqual(asked, [('sonnet', False, False, False), ('fable', False, False, True),
                                 ('fable', True, True, True), ('fable', True, True, True)])
        self.assertEqual(store.item(key)['state'], 'exhausted')
        # ran out on plain Fable before the research rung existed: it starts there
        del asked[:]
        store = self.run_pipeline([key], providers={'replay': Counting()}, routes=ladder[:2])
        self.again(store, ladder, providers={'replay': Counting()})
        self.assertEqual([a[:2] for a in asked], [('sonnet', False), ('fable', False), ('fable', True), ('fable', True)])
        tools = translate.Claude.tools
        self.assertEqual(tools(False), ['--tools', ''])
        self.assertEqual(tools(True), ['--tools', 'WebSearch,WebFetch', '--allowedTools', 'WebSearch,WebFetch'])
        self.assertEqual(tools(False, True), ['--tools', 'Read,Grep,Glob', '--allowedTools', 'Read,Grep,Glob'], 'the folder: reading and searching, no shell, no writing')
        self.assertEqual(tools(True, True)[1], 'Read,Grep,Glob,WebSearch,WebFetch')

    def test_a_function_named_like_a_rust_keyword_can_be_answered(self):
        """`yield` (kernel/sched/syscalls.c) ran out of every rung with "the reply contained no Rust function": the request
        asked for `fn yield(`, which is not Rust, and the reader did not know `fn r#yield(`."""
        from anvil import translate, contract
        self.tmp = tempfile.TemporaryDirectory()
        c = dict(name='yield', params=[], ret=dict(kind='void'))
        self.assertIn('fn r#yield()', contract.rust_signature(c))
        src = '#[no_mangle]\npub unsafe extern "C" fn r#yield() {\n}\n'
        self.assertEqual(translate.extract_rust('```rust\n' + src + '```', 'yield'), src)
        self.assertIsNone(contract.abi_problem(c, src))

    def test_a_result_shown_wrong_is_logged_with_its_rust_and_the_reason(self):
        """Owner, 29 December 2026: "make sure its logged well with exact reason". 11 of 38 results refused on 28 December
        had left no pointer to the Rust that was refused."""
        from anvil import explain, commands
        key = 'lib/string.c::strcmp'                      # its recorded answer is always wrong
        store = self.run_pipeline([key])
        d = store.item(key)['data']; wrong = d['cand']
        store.move(key, 'verified', data=dict(oracle=d['oracle'], stats=d.get('stats'), result=dict(rust=wrong, provider='replay', model='m', route=0, attempt=1)))
        commands.recheck(store, ('verified',))
        from anvil.pipeline import Pipeline, load_config
        from anvil import translate
        cfg = load_config('/nonexistent'); cfg.update(routes=[dict(provider='replay', model='', attempts=1)], workers=2)
        eng = Pipeline(OUT, store, cfg, providers={'replay': translate.Replay(Path(__file__).parent / 'replay')}).engine()
        eng.run(until_idle=True, horizon=5)
        rows, _ = explain.of(store, key)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['rust'], wrong); self.assertEqual(rows[0]['written_by'], dict(provider='replay', model='m'))
        self.assertIn('give a different result than the C original', rows[0]['why']); self.assertTrue(rows[0]['checker'])
        self.assertEqual([(p[0], p[1]) for p in explain.pending(store) if p[0] == 'shown wrong'], [('shown wrong', key)])

    def test_a_new_version_tries_the_set_aside_again(self):
        """Owner rule of 27 December 2026: every new method of study gives what was set aside another go. A new Anvil
        version is one, also when the capability name stays."""
        import anvil
        store = self.run_pipeline(['kernel/printk/printk.c::_printk'])
        self.assertEqual(store.counts(), {'unsupported': 1})
        seen = lambda: sum(1 for (k,) in store.db.execute("select kind from events where kind like 'revived by capability%'"))
        self.again(store, [dict(provider='replay', model='', attempts=3)])
        self.assertEqual(seen(), 0, 'the same version is not a new go')
        old = anvil.VERSION
        try:
            anvil.VERSION = old + '.test'
            self.again(store, [dict(provider='replay', model='', attempts=3)])
        finally:
            anvil.VERSION = old
        self.assertEqual(seen(), 1)
        self.assertEqual(store.counts(), {'unsupported': 1}, 'tried again and, nothing having changed, set aside again')

    def test_retry_can_be_limited(self):
        from anvil import commands
        from anvil.pipeline import load_config
        store = self.run_pipeline(['lib/string.c::strcmp', 'kernel/printk/printk.c::_printk', 'lib/string.c::no_such_function'])
        self.assertEqual(store.counts(), {'exhausted': 1, 'unsupported': 2})
        cfg = load_config('/nonexistent'); cfg.update(routes=[dict(provider='replay', model='', attempts=3)])
        self.assertEqual(commands.retry(store, cfg, ['unsupported', 'exhausted'], limit=1), 1)
        self.assertEqual(store.counts(), {'exhausted': 1, 'unsupported': 1, 'new': 1})

    def test_an_error_that_needs_an_unaligned_buffer_is_caught(self):
        """The recorded answer returns NULL for every `start` that is not 8-byte aligned. 0.2.0 called it verified: every
        buffer came from malloc and was 16-byte aligned. Half of the byte buffers now start off alignment."""
        key = 'lib/string.c::memchr_inv'
        store = self.run_pipeline([key])
        it = store.item(key)
        self.assertEqual(it['state'], 'exhausted'); self.assertEqual({h['stage'] for h in it['data']['history']}, {'behaviour'})

    def test_provider_trouble_never_costs_an_item(self):
        from anvil import translate
        from anvil.engine import Limited, Transient, Infra
        real = translate.Replay(Path(__file__).parent / 'replay')
        calls = {'n': 0}

        class Moody:
            def ask(self, prompt, model, meta):
                calls['n'] += 1
                if calls['n'] == 1:
                    raise Limited('provider:replay', time.time() + 2, 'usage limit')
                if calls['n'] == 2:
                    raise Transient('529 overloaded', retry_after=0.2)
                if calls['n'] == 3:
                    raise Infra('provider:replay', 'not signed in')
                if calls['n'] == 4:
                    raise RuntimeError('client crashed in a new way')
                return real.ask(prompt, model, meta)
        store = self.run_pipeline(['lib/math/int_pow.c::int_pow'], providers={'replay': Moody()})
        it = store.item('lib/math/int_pow.c::int_pow')
        # the bug parks the item for ten minutes; everything before it cost nothing
        self.assertIn(it['state'], ('verified', 'parked'))
        self.assertEqual(it['data'].get('attempt', it['data'].get('result', {}).get('attempt')), 1, 'no attempt was charged for provider trouble')
        kinds = {f['cls'] for f in store.faults()}
        self.assertTrue({'limited', 'transient', 'infra', 'bug'} <= kinds, kinds)


if __name__ == '__main__':
    unittest.main(verbosity=2)
