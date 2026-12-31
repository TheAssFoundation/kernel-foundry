# SPDX-License-Identifier: GPL-2.0-only
"""The test of the test. Needs rustc and the LLVM tools, no corpus and no model.

Two things are pinned down here:

  * Which single edits count as a damaged copy. An operator that never fires leaves the operation it was meant for
    unchallenged (the old `&` pattern only ever matched a reference in front of a parenthesis).
  * Which damaged copies count at all. A copy that compiles to the same object code as the translation is the same
    program; no input can tell them apart, so it says nothing about the inputs."""
import inspect, json, os, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from anvil import check

SIG = '#[no_mangle]\npub unsafe extern "C" fn f(a: u64, b: u64, v: *mut u64) -> u64 {\n'


def copies(body, n=200):
    """Every damaged copy of a function with this body, as the text of the body alone."""
    src = SIG + body + '\n}\n'
    return [m[len(SIG):-3] for m in check.mutants_of(src, n, 0)]


class Operators(unittest.TestCase):
    def test_binary_and_becomes_or(self):
        self.assertIn('    return a | b;', copies('    return a & b;'))

    def test_binary_or_becomes_and(self):
        self.assertIn('    return a & b;', copies('    return a | b;'))

    def test_xor_becomes_or(self):
        self.assertIn('    return a | b;', copies('    return a ^ b;'))

    def test_or_assign_becomes_and_assign(self):
        self.assertIn('    *v |= a;\n    return b;'.replace('|=', '&='), copies('    *v |= a;\n    return b;'))

    def test_and_assign_becomes_or_assign(self):
        self.assertIn('    *v |= !a;\n    return b;', copies('    *v &= !a;\n    return b;'))

    def test_xor_assign_becomes_or_assign(self):
        self.assertIn('    *v |= a;\n    return b;', copies('    *v ^= a;\n    return b;'))

    def test_add_assign_and_sub_assign_swap(self):
        self.assertIn('    *v -= a;\n    return b;', copies('    *v += a;\n    return b;'))
        self.assertIn('    *v += a;\n    return b;', copies('    *v -= a;\n    return b;'))

    def test_plus_and_minus_swap(self):
        self.assertIn('    return a - b;', copies('    return a + b;'))
        self.assertIn('    return a + b;', copies('    return a - b;'))

    def test_a_not_is_dropped(self):
        self.assertIn('    *v &= a;\n    return b;', copies('    *v &= !a;\n    return b;'))

    def test_atomic_methods_swap(self):
        body = '    return core::sync::atomic::AtomicU64::from_ptr(v).{}(a, core::sync::atomic::Ordering::SeqCst);'
        for was, now in (('fetch_or', 'fetch_and'), ('fetch_and', 'fetch_or'), ('fetch_xor', 'fetch_or'), ('fetch_add', 'fetch_sub'), ('fetch_sub', 'fetch_add')):
            self.assertIn(body.format(now), copies(body.format(was)), was)

    def test_a_tail_expression_is_a_return_value(self):
        got = copies('    let old = *v;\n    *v = a;\n    old')
        self.assertIn('    let old = *v;\n    *v = a;\n    !(old)', got)
        self.assertIn('    let old = *v;\n    *v = a;\n    (old).wrapping_add(1)', got)

    def test_a_reference_is_not_an_operator(self):
        body = '    let r = &a;\n    let s: &u64 = &*v;\n    let t = core::ptr::read(&b);\n    return *r + *s + t;'
        self.assertFalse([c for c in copies(body) if '|' in c])

    def test_logical_and_is_not_two_bit_operators(self):
        got = copies('    if a > 1 && b > 1 { return 1; }\n    return 0;')
        self.assertIn('    if a > 1 || b > 1 { return 1; }\n    return 0;', got)
        self.assertFalse([c for c in got if '|&' in c or '&|' in c])

    def test_an_arrow_is_not_a_minus(self):
        src = 'unsafe fn g(x: u64) -> u64 {\n    return x;\n}\n' + SIG + '    return g(a);\n}\n'
        self.assertFalse([m for m in check.mutants_of(src, 200, 0) if '+>' in m])

    def test_nothing_is_damaged_inside_comments(self):
        quiet = copies('    return a;')
        loud = copies('    /* a & b | 1 << 0, a + b - 1 */\n    return a; // a ^ b, !a, a += 1')
        self.assertEqual(len(quiet), len(loud))

    def test_a_statement_is_left_out(self):
        self.assertIn('    g(a, v);\n\n    return b;', copies('    g(a, v);\n    *v = a;\n    return b;'))
        self.assertIn('\n    *v = a;\n    return b;', copies('    g(a, v);\n    *v = a;\n    return b;'))
        self.assertIn('    (*v).n = 0;\n\n    return b;', copies('    (*v).n = 0;\n    (*v).m |= a;\n    return b;'))

    def test_a_declaration_or_a_return_is_not_left_out(self):
        for body in ('    let x = g(a);\n    return x;', '    if a == b { return a; }\n    return b;', '    while a != b {\n        break;\n    }\n    return b;'):
            want = [l for l in body.split('\n') if l.strip()]
            for c in copies(body):
                self.assertEqual(len([l for l in c.split('\n') if l.strip()]), len(want), c)

    def test_assembly_is_damaged_only_in_its_instructions(self):
        body = '    core::arch::asm!(\n        "lock or qword ptr [{p}], {i}",\n        p = in(reg) v,\n        i = in(reg) a,\n        options(nostack)\n    );\n    return b;'
        got = copies(body)
        self.assertIn(body.replace('lock or qword', 'lock and qword'), got)
        self.assertIn('\n    return b;', got)
        self.assertFalse([c for c in copies('    say("or a, b");\n    return b;') if '"and' in c], 'an ordinary string is text')
        self.assertIn(body.replace('lock or qword', 'xaddq x').replace('xaddq x', 'xchgq x'), copies(body.replace('lock or qword', 'xaddq x')))

    def test_the_signature_is_never_damaged(self):
        for m in check.mutants_of(SIG + '    return a + b;\n}\n', 200, 0):
            self.assertTrue(m.startswith(SIG), m)


# What a translator writes when it follows rule 7 ("helpers must be translated too") for an instrumented atomic in a
# kernel without KASAN and KCSAN: the three hooks do nothing, the last function does the work.
WRAPPER = '''#[repr(C)]
pub struct atomic64_t {
    pub counter: i64,
}

unsafe fn kasan_check_write(_p: *const u8, _size: u32) -> bool {
    return true;
}

unsafe fn kcsan_check_access(_ptr: *const u8, _size: u64, _type: i32) {}

unsafe fn instrument_atomic_read_write(v: *const u8, size: u64) {
    kasan_check_write(v, size as u32);
    kcsan_check_access(v, size, (1 << 2) | (1 << 0) | (1 << 1));
}

#[no_mangle]
pub unsafe extern "C" fn atomic_long_or(i: i64, v: *mut atomic64_t) {
    instrument_atomic_read_write(v as *const u8, core::mem::size_of::<atomic64_t>() as u64);
    (*v).counter |= i;
}
'''
CHECKED = '''#[no_mangle]
pub unsafe extern "C" fn sum(a: i32, b: i32) -> i32 {
    let flags = (1 << 2) | (1 << 0);
    a + b
}
'''


class Layout(unittest.TestCase):
    """A field declared at another byte than the C has it (step 6.4). `choose_sched_idle_rq` was accepted with
    `policy` at byte 680 instead of 768: no input had the two bytes differ in a way the function showed."""
    P = dict(role='rec', tname='task', cname='struct task', size=1024, name='p', ptrs=[dict(off=16, path='next')],
             leaves=[dict(kind='int', off=0, bits=32, signed=False, path='state'), dict(kind='int', off=768, bits=32, signed=False, path='policy'),
                     dict(kind='int', off=156, bits=32, signed=False, path='cfs.h_nr_idle'), dict(kind='int', off=160, bits=32, signed=False, path='cfs.other'),
                     dict(kind='bits', bit=8000, width=1, signed=False, path='flag')])
    C = dict(name='f', params=[P])

    def problem(self, body, unused=()):
        with tempfile.TemporaryDirectory() as t:
            use = ''.join(f'    let _ = (*p).{f};\n' for f in ('state', 'next', 'policy', 'h_nr_idle', 'cfs', 'mine', 'flag') if f + ':' in body and f not in unused)
            return check.offset_problem(self.C, '#[repr(C)]\npub struct task {\n' + body + '\n}\nunsafe fn g(p: *mut task) {\n' + use + '}\n', t)

    def test_a_field_at_the_wrong_byte_is_refused_with_both_numbers(self):
        got = self.problem('    _pad: [u8; 680],\n    pub policy: u32,')
        self.assertIn('`task.policy` is at byte 680', got)
        self.assertIn('byte 768', got)

    def test_the_right_bytes_pass(self):
        self.assertIsNone(self.problem('    pub state: u32,\n    _a: [u8; 12],\n    pub next: *mut task,\n    _b: [u8; 744],\n    pub policy: u32,'))

    def test_a_nested_field_may_be_named_by_its_last_part_or_as_a_whole(self):
        self.assertIsNone(self.problem('    _a: [u8; 156],\n    pub h_nr_idle: u32,'))
        self.assertIsNone(self.problem('    _a: [u8; 156],\n    pub cfs: [u32; 2],'))
        self.assertIn('byte 156', self.problem('    _a: [u8; 152],\n    pub h_nr_idle: u32,'))

    def test_names_the_c_does_not_have_and_bit_fields_are_left_alone(self):
        self.assertIsNone(self.problem('    pub mine: u64,\n    pub flag: u8,'))

    def test_a_wrong_field_the_code_never_touches_is_left_alone(self):
        self.assertIsNone(self.problem('    pub state: u32,\n    _pad: [u8; 676],\n    pub policy: u32,', unused=('policy',)))

    def test_a_record_the_translation_does_not_declare_is_left_alone(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertIsNone(check.offset_problem(self.C, 'pub struct other { pub policy: u32 }', t))


class Controls(unittest.TestCase):
    """The planted defects of `anvil controls` (step 6.7a): one of each kind that fits, and none the checker's own copies make."""
    SRC = ('#[repr(C)]\npub struct t { _pad: [u8; 680], pub policy: u32 }\n#[no_mangle]\npub unsafe extern "C" fn f(p: *mut t, n: u64) -> i64 {\n'
           '    if n == 0 { return -22; }\n    let v = (*p).policy as u64;\n    let q = (p as *mut u8).add(4);\n    v.wrapping_add(n) as i64\n}\n')

    def test_one_plant_of_each_kind(self):
        from anvil import controls
        got = dict(controls.plant(self.SRC, 1))
        self.assertEqual(sorted(got), ['cut to 32 bits', 'field moved', 'one element further', 'other error number', 'saturates'])
        self.assertIn('[u8; 688]', got['field moved']); self.assertIn('return -23;', got['other error number'])
        self.assertIn('.add(5)', got['one element further']); self.assertIn('saturating_add', got['saturates'])
        self.assertIn('as u32 as u64', got['cut to 32 bits'])
        own = set(check.mutants_of(self.SRC, 500, 0))
        self.assertFalse(own & set(got.values()), 'a plant the checker also makes itself would test nothing new')

    def test_the_real_controls_are_whole(self):
        import json
        from anvil import controls
        rows = [json.loads(l) for l in controls.REAL.read_text().splitlines() if l.strip()]
        self.assertGreaterEqual(len(rows), 73)
        for r in rows:
            self.assertTrue(r['key'] and r['origin'] and r['why'] and 'fn ' in r['rust'])


class AskedAgain(unittest.TestCase):
    """Before an input counts against a translation both sides are asked again (0.6.2), and a telling input is kept."""

    def test_an_answer_the_c_takes_back_does_not_count(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as t:
            w = Path(t)
            answers = iter([['1', '9', '3'], ['1', '2', '3']])          # asked twice more: input 1 changes its answer
            with mock.patch.object(check, 'run_driver', lambda *a, **k: next(answers)), mock.patch.object(check, 'run', lambda *a, **k: mock.Mock(ok=False, out='')):
                exp, bad, back = check.confirm(w / 'rs', w / 'v.bin', ['1', '2', '3'], ['1', '7', '4'], [1, 2], w)
        self.assertEqual((exp, bad, back), (['1', '~', '3'], [2], 1))

    def test_out_of_time_in_the_row_is_asked_alone(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as t:
            w = Path(t)
            with mock.patch.object(check, 'run_driver', lambda *a, **k: ['1', '2']), mock.patch.object(check, 'run', lambda *a, **k: mock.Mock(ok=True, out='same words')):
                exp, bad, back = check.confirm(w / 'rs', w / 'v.bin', ['1', '2'], ['1', '!sig 14'], [1], w)
        self.assertEqual((bad, back), ([], 0))

    def test_an_answer_that_depends_on_the_address_of_the_program_is_no_evidence(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as t:
            w = Path(t)
            def ran(exe, *a, **k):
                return ['1', '5', '!sig 14'] if exe == 'other' else ['1', '2', '3']
            with mock.patch.object(check, 'run_driver', ran), mock.patch.object(check, 'run', lambda *a, **k: mock.Mock(ok=False, out='')):
                exp, bad, back = check.confirm(w / 'rs', w / 'v.bin', ['1', '2', '3'], ['7', '7', '7'], [0, 1, 2], w, moved=lambda: 'other')
                self.assertEqual((exp, bad, back), (['1', '~', '3'], [0, 2], 1), 'only the input on which the moved C changed its answer goes')
                self.assertEqual(check.confirm(w / 'rs', w / 'v.bin', ['1', '2', '3'], ['7', '7', '7'], [0, 1, 2], w, moved=lambda: None)[1], [0, 1, 2])

    def test_a_row_cut_off_by_the_clock_is_asked_again_whole(self):
        from unittest import mock
        n = 100
        want = [str(i) for i in range(n)]
        got = want[:10] + ['!lost'] * 90                      # cut off after ten
        with tempfile.TemporaryDirectory() as t:
            w = Path(t)
            def ran(exe, *a, **k):
                return [*want[:99], 'wrong'] if exe == 'rs' else want
            with mock.patch.object(check, 'run_driver', ran), mock.patch.object(check, 'run', lambda *a, **k: mock.Mock(ok=False, out='')):
                exp, bad, back = check.confirm('rs', w / 'v.bin', want, got, list(range(10, n)), w)
        self.assertEqual((bad, back), ([99], 0), 'answers that were only late are forgiven, a wrong one is not')

    def test_every_late_input_is_asked_alone_and_a_real_failure_ends_it(self):
        from unittest import mock
        n = 100
        want, late = [str(i) for i in range(n)], ['!sig 14'] * n
        for stuck in (None, 70):
            asked = []
            def alone(cmd, **k):
                asked.append(int(cmd[3])); rust = cmd[0] == 'rs'
                return mock.Mock(ok=not (rust and asked[-1] == stuck), out='same words')
            with tempfile.TemporaryDirectory() as t:
                w = Path(t)
                with mock.patch.object(check, 'run_driver', lambda exe, *a, **k: late if exe == 'rs' else want), mock.patch.object(check, 'run', alone):
                    exp, bad, back = check.confirm('rs', w / 'v.bin', want, late, list(range(n)), w)
            if stuck is None:
                self.assertEqual((bad, max(asked)), ([], n - 1), 'slow is not wrong')
            else:
                self.assertIn(stuck, bad); self.assertEqual(max(asked), stuck, 'the first that fails alone settles it')

    def test_telling_inputs_are_kept_per_function_and_shape(self):
        with tempfile.TemporaryDirectory() as t:
            units = type('U', (), dict(cache=str(Path(t) / 'objcache')))()
            rec, o = dict(key='a.c::f'), dict(contract=dict(name='f', params=[]))
            self.assertEqual(check.kept(units, rec, o), [])
            check.keep(units, rec, o, [b'\x01\x02', b'\x03']); check.keep(units, rec, o, [b'\x03', b'\x04'])
            self.assertEqual(check.kept(units, rec, o), [b'\x01\x02', b'\x03', b'\x04'])
            self.assertEqual(check.kept(units, rec, dict(contract=dict(name='f', params=[1]))), [], 'another shape of inputs, another file')


class Across(unittest.TestCase):
    """0.6.3: the fuzzer explores the translation too, and the planted set stands still."""

    def test_the_fuzzer_sees_the_branches_of_the_rust(self):
        from anvil import fuzz
        with tempfile.TemporaryDirectory() as t:
            lib, err = check.compile_rust('#[no_mangle] pub extern "C" fn f(a: u64) -> u64 { if a == 0x5eed_1234 { 1 } else { a } }', t, 'fz', flags=fuzz.RUST_COVERAGE)
            self.assertIsNotNone(lib, err)
            names = check.run(['llvm-nm', lib], timeout=60).out
            self.assertIn('__sanitizer_cov_trace_const_cmp', names, 'comparisons are reported to libFuzzer')

    def test_the_planted_set_is_written_down(self):
        from anvil import controls
        rows = json.loads(controls.PLANTED.read_text())['from']
        self.assertGreaterEqual(len(rows), 170)
        self.assertTrue(all(len(h) == 64 for _, h in rows))


class SameCode(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.work = Path(self.dir.name)

    def tearDown(self):
        self.dir.cleanup()

    def object_of(self, src, name):
        lib, err = check.compile_rust(src, self.work, name)
        self.assertIsNotNone(lib, err)
        oid = check.object_id(lib)
        self.assertIsNotNone(oid, 'the translation\'s own object must be found in the library')
        return oid

    def test_an_edit_in_code_that_does_nothing_is_the_same_program(self):
        self.assertEqual(self.object_of(WRAPPER, 'rs'), self.object_of(WRAPPER.replace('(1 << 2)', '(2 << 2)'), 'm0'))
        self.assertEqual(self.object_of(WRAPPER, 'rs'), self.object_of(WRAPPER.replace('return true;', 'return Default::default();'), 'm1'))

    def test_an_edit_in_code_that_works_is_another_program(self):
        self.assertNotEqual(self.object_of(WRAPPER, 'rs'), self.object_of(WRAPPER.replace('counter |= i', 'counter &= i'), 'm0'))

    def test_the_file_name_is_not_part_of_the_program(self):
        """`a + b` can panic, and a panic message names the source file. The damaged copies are compiled from files with
        other names; that alone must not make them look different."""
        self.assertEqual(self.object_of(CHECKED, 'rs'), self.object_of(CHECKED, 'm7'))
        self.assertEqual(self.object_of(CHECKED, 'rs'), self.object_of(CHECKED.replace('(1 << 2)', '(2 << 2)'), 'm8'))
        self.assertNotEqual(self.object_of(CHECKED, 'rs'), self.object_of(CHECKED.replace('a + b', 'a - b'), 'm9'))

    def test_a_copy_the_compiler_never_finishes_is_skipped(self):
        """crc32_be builds its table at compile time. Without the loop's `i += 1` rustc never ends; 0.3.1 took that for a
        busy machine and put the whole function back in the queue, for ever."""
        from unittest import mock
        from anvil.engine import Transient
        with mock.patch.object(check, 'compile_rust', side_effect=Transient('rustc timed out')):
            exe, verdict, _ = check.build_candidate(dict(contract={}), None, {}, '', self.work, 'm0')
            self.assertIsNone(exe); self.assertEqual(verdict['stage'], 'compile')
            with self.assertRaises(Transient):
                check.build_candidate(dict(contract={}), None, {}, '', self.work, 'rs', role='translation')

    def test_compile_errors_still_name_the_translators_lines(self):
        lib, err = check.compile_rust('#[no_mangle]\npub unsafe extern "C" fn f() -> u32 {\n    let x: u32 = "no";\n    x\n}\n', self.work)
        self.assertIsNone(lib)
        self.assertIn('candidate.rs:3:', err)
        self.assertNotIn(str(self.work), err)


class Outdated(unittest.TestCase):
    """Which stored answers of the C `recheck --rebuild` makes anew. One it misses is compared with what today's driver
    prints, the C seems to take its answers back, and a good result is filed as weak."""
    def oracle(self, line, **contract):
        from anvil import contract as contracts
        from anvil.oracle import SAN
        return dict(san=SAN, contract=dict(dict(inputs=contracts.INPUTS), **contract), tune_expected=['0', line], held_expected=['~'])

    def test_a_function_folded_into_the_original_is_not_offered_and_is_named(self):
        """27 December 2026: `__x64_sys_stat` was refused at the link step 9 times by three models. They called
        `vfs_fstatat`, which the compiler had folded into the original; the checker then named symbols they never wrote."""
        from anvil import translate
        o = dict(units=['fs/stat.o', 'lib/usercopy.o'], callable=['_copy_to_user', 'generic_fillattr', 'vfs_fstatat'],
                 live=['__x64_sys_stat', '_copy_to_user', 'generic_fillattr', 'vfs_statx'],
                 contract=dict(world=dict(globals=[dict(sym='overflowuid')], consts=[], stubs=[dict(name='getname_flags')], asm=[])))
        symbols = {'vfs_fstatat': ['fs/stat.o'], '_copy_to_user': ['lib/usercopy.o'], 'overflowuid': ['kernel/sys.o'], 'getname_flags': ['fs/namei.o'],
                   'strlen': ['lib/string.o']}
        self.assertEqual(translate.callable_now(o), ['_copy_to_user', 'generic_fillattr'], 'the prompt offers only what exists as a function')
        self.assertEqual(translate.folded(o, ['_copy_to_user', 'abort', 'overflowuid', 'getname_flags', 'vfs_fstatat', 'strlen'], symbols), ['vfs_fstatat'])
        old = dict(o, live=None)
        self.assertEqual(translate.callable_now(old), o['callable'], 'an oracle that does not say what stayed alive is read as before')
        self.assertEqual(translate.folded(old, ['vfs_fstatat'], symbols), [])

    def test_host_programs_are_taken_out_and_nothing_is_lost(self):
        """Owner, 27 December 2026: functions of build tools are not kernel code: out of the queue and of every count."""
        import json, tempfile
        from pathlib import Path
        from anvil import census, commands
        from anvil.store import Store
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'tu.jsonl').write_text(json.dumps(dict(obj='lib/a.o', flags=['-O2', '-D__KERNEL__'])) + '\n' + json.dumps(dict(obj='scripts/mod/modpost.o', flags=['-O2'])) + '\n')
            host = census.host_units(tmp)
            self.assertEqual(host, {'scripts/mod/modpost.o'})
            store = Store(Path(tmp) / 'state')
            fns = {'lib/a.c::f': dict(tu='lib/a.o'), 'scripts/mod/modpost.c::g': dict(tu='scripts/mod/modpost.o'), '/usr/include/stdlib.h::atol': dict(tu='scripts/mod/modpost.o')}
            for k in fns:
                store.add(k, 'new')
            store.move('scripts/mod/modpost.c::g', 'verified', data=dict(result=dict(rust='abc')))
            self.assertEqual(commands.host_out(store, fns, host), {'verified': 1, 'new': 1})
            self.assertEqual(store.counts(), {'new': 1, 'host': 2})
            g = store.item('scripts/mod/modpost.c::g')
            self.assertEqual((g['data']['was'], g['data']['result']), ('verified', dict(rust='abc')), 'the translation and what it was stay')
            self.assertEqual(commands.host_out(store, fns, host), {}, 'a second time changes nothing')

    def test_the_index_joins_what_is_known_about_a_function(self):
        """27 December 2026, for models to look things up: functions, pointers, what did not match."""
        import json, tempfile
        from pathlib import Path
        from anvil import index
        from anvil.store import Store
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / 'state')
            o = store.put_json(dict(contract=dict(variant='strings', params=[dict(name='s', role='buf', elem=1, len='cstr', char=True, const=True)]),
                                    stats=dict(tune_valid=10, held_valid=5), callable=['g', 'h'], live=['f', 'g'], units=['a.o']))
            store.add('a.c::f', 'new'); store.move('a.c::f', 'exhausted', reason='last failure: link · attempts: link, link',
                                                   data=dict(oracle=o, history=[dict(stage='link')], feedback='the translation calls `h`.'))
            store.add('a.c::v', 'new'); store.move('a.c::v', 'unsupported', reason='needs zero_page_pfn (not declared in its unit)', data={})
            ptr = dict(c='const char *', kind='ptr', name='s', to='char', const=True)
            fn = lambda n, calls: dict(key='a.c::' + n, file='a.c', line=1, name=n, ret=dict(c='int'), params=[ptr], tier='T1', calls=calls, tu='a.o')
            fns = {'a.c::f': fn('f', ['g']), 'a.c::g': fn('g', []), 'a.c::v': fn('v', ['f'])}
            got = index.build(store, fns, Path(tmp) / 'index', '0', now=0)
            rows = lambda name: [json.loads(l) for l in (Path(tmp) / 'index' / name).read_text().splitlines()]
            f = next(r for r in rows('functions.jsonl') if r['key'] == 'a.c::f')
            self.assertEqual((f['state'], f['signature'], f['may_call'], f['refusals']), ('exhausted', 'int f(const char * s)', ['g'], ['link']))
            self.assertEqual(next(r for r in rows('functions.jsonl') if r['key'] == 'a.c::g')['state'], 'not queued')
            self.assertEqual(next(r for r in rows('pointers.jsonl') if r['key'] == 'a.c::f')['test_shape'], 'buffer, element 1 byte(s), length rule cstr, text, read only')
            self.assertEqual({r['key']: r['checker_said'] for r in rows('unmatched.jsonl')}, {'a.c::f': 'the translation calls `h`.', 'a.c::v': ''})
            self.assertEqual(next(r for r in rows('calls.jsonl') if r['name'] == 'f')['called_by'], ['v'])
            self.assertIn('exhausted\t1\tlast failure: link\t', (Path(tmp) / 'index' / 'reasons.tsv').read_text())
            self.assertEqual((got['functions'], got['pointers'], got['unmatched']), (3, 3, 2))

    def test_an_answer_cut_by_the_old_driver_is_made_anew(self):
        from anvil import commands, driver
        import inspect
        self.assertIn(f'#define FOLD {commands.FOLD}\n', inspect.getsource(driver), 'commands.FOLD and the driver disagree')
        self.assertFalse(commands.outdated(self.oracle('0 a=1')))
        self.assertFalse(commands.outdated(self.oracle('x' * commands.FOLD)), 'as long as the fold: printed as it always was')
        self.assertTrue(commands.outdated(self.oracle('x' * 3790)), 'cut near 3,800 bytes by the driver of 0.5.1')
        self.assertFalse(commands.outdated(self.oracle('x' * commands.FOLD + ' rest=0123456789abcdef !ptr')), 'folded by today\'s driver')
        held = self.oracle('0'); held['held_expected'] = ['x' * 3790]
        self.assertTrue(commands.outdated(held), 'the hidden inputs count as well')

    def test_inputs_judged_by_the_older_sanitized_build_are_made_anew(self):
        """30 December 2026 (A-MEM2): `*(u32 *)p` at the last three bytes of an object ran over its end, the C's sanitizer
        checked only the cell the read begins in, and 1,618 such inputs in 37 functions counted as inside the contract."""
        from anvil import commands, oracle
        self.assertIn('-fmax-type-align=1', oracle.VARIANT['san'])
        self.assertNotIn('-fmax-type-align=1', oracle.VARIANT['plain'])
        old = self.oracle('0 a=1'); del old['san']
        self.assertTrue(commands.outdated(old), 'made before the rule')
        self.assertTrue(commands.outdated(dict(self.oracle('0 a=1'), san=oracle.SAN - 1)))
        self.assertFalse(commands.outdated(self.oracle('0 a=1')))

    def test_a_world_of_an_older_version_is_made_anew(self):
        from anvil import commands, world
        self.assertTrue(commands.outdated(self.oracle('0', world=dict(version=world.VERSION - 1))))
        self.assertTrue(commands.outdated(self.oracle('0', world=dict(roots=[]))), 'no version recorded: version 1')
        self.assertFalse(commands.outdated(self.oracle('0', world=dict(version=world.VERSION))))



class StandIn(unittest.TestCase):
    """RDSEED and RDRAND answer from the input (A-OR1): the same program run twice says the same."""

    def test_a_random_number_instruction_is_answered_the_same_twice(self):
        import os, subprocess
        quiet = dict(os.environ, ASAN_OPTIONS='detect_leaks=0')      # the leak check needs ptrace, which a sandbox may not give
        from anvil import oracle, driver
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'p.c').write_text(driver.PRELUDE.split('#define GUARD')[0] + driver.RD + r"""
static void on(int s,siginfo_t*si,void*uc){(void)si;if(s==SIGILL&&rd_is(uc)&&rd_put(uc,rd_next()))return;_exit(9);}
__attribute__((noinline)) static int seed(unsigned long*v){_Bool ok;__asm__ volatile("rdseed %[o]":"=@ccc"(ok),[o]"=r"(*v));return ok;}
__attribute__((noinline)) static int rnd32(unsigned*v){_Bool ok;__asm__ volatile("rdrand %[o]":"=@ccc"(ok),[o]"=r"(*v));return ok;}
int main(int c,char**a){struct sigaction sa;memset(&sa,0,sizeof sa);sa.sa_sigaction=on;sa.sa_flags=SA_SIGINFO;sigaction(SIGILL,&sa,0);
  blob=(const uint8_t*)a[1];blen=strlen(a[1]);unsigned long v=0;unsigned w=0;
  for(int i=0;i<12;i++){int ok=seed(&v);printf("%d %lx ",ok,v);ok=rnd32(&w);printf("%d %x\\n",ok,w);}return 0;}
""")
            # plain, and sanitized: there the program is 33 MB of disassembly and a first form found nothing in it
            for flags in ([], ['-fsanitize=address']):
                subprocess.run(['clang', '-O2', *flags, '-o', str(d / 'p'), str(d / 'p.c')], check=True)
                first = subprocess.run([str(d / 'p'), 'abc'], capture_output=True, text=True, env=quiet).stdout
                self.assertNotEqual(first, subprocess.run([str(d / 'p'), 'abc'], capture_output=True, text=True, env=quiet).stdout, 'the processor gave the same numbers twice')
                self.assertEqual(oracle.standin(d / 'p'), 2)
                runs = [subprocess.run([str(d / 'p'), x], capture_output=True, text=True, env=quiet) for x in ('abc', 'abc', 'abd')]
                self.assertEqual([r.returncode for r in runs], [0, 0, 0])
                self.assertEqual(runs[0].stdout, runs[1].stdout)
                self.assertNotEqual(runs[0].stdout, runs[2].stdout)
                oks = [l.split()[0] for l in runs[0].stdout.splitlines()] + [l.split()[0] for l in runs[2].stdout.splitlines()]
                self.assertIn('1', oks)
                self.assertTrue(all(l.split()[1] == '0' for r in runs for l in r.stdout.splitlines() if l.split()[0] == '0'), 'no number: the register is 0')
                self.assertEqual(oracle.standin(d / 'p'), 0)


class Declared(unittest.TestCase):
    """A C function declared with a wider return than the C has (A-DECL1, the owner's "Both" of 31 Dec 2026): the
    declaration check refuses before any run, and a test that runs the Rust with junk above the C's bits is the proof.
    On 31 Dec both said "passes" for the four known cases, because the table of return widths was missing."""
    OUT = Path('out/anvil')
    FOUR = {'arch/x86/events/amd/core.c::amd_pmu_disable_event': True, 'fs/fs_dirent.c::fs_umode_to_dtype': True,
            'drivers/tty/tty_ioctl.c::tty_get_frame_size': False, 'drivers/tty/vt/vt.c::do_take_over_console': False}

    def setUp(self):
        from anvil import census, oracle, facts
        from anvil.store import Store
        self.corpus = self.OUT / 'corpus' / 'lab'
        if not (self.corpus / facts.TRAPS).exists() or not (self.OUT / 'state').exists():
            self.skipTest('needs the lab corpus with its cards and the store')
        self.units = oracle.Units(self.corpus, self.OUT / 'objcache'); self.store = Store(self.OUT / 'state')
        self.recs = {f['key']: f for f in census.load(self.corpus) if f['key'] in self.FOUR}

    def stored(self, key):
        d = (self.store.item(key) or {}).get('data') or {}
        ref = (d.get('result') or {}).get('rust') or d.get('cand')
        if not ref or not d.get('oracle'):
            self.skipTest('no stored translation of ' + key)
        return (self.store.get(ref).decode() if len(ref) == 64 else ref), self.store.get_json(d['oracle'])

    def test_the_table_of_widths_is_there_without_a_new_build_of_the_cards(self):
        from anvil import facts
        with tempfile.TemporaryDirectory() as t:
            c = Path(t) / 'lab'; c.mkdir()
            for f in self.corpus.iterdir():
                if f.name != facts.RETS:
                    os.symlink(f.resolve(), c / f.name)
            table = facts.rets(c)
            self.assertEqual((table.get('tty_get_char_size'), table.get('redraw_screen')), (8, 0))
            self.assertTrue((c / facts.RETS).exists()); self.assertEqual(facts.rets(c), table)

    def test_the_declaration_check_is_on_and_refuses_the_four(self):
        self.assertIn("os.environ.get('ANVIL_TRAPS', 'decl')", inspect.getsource(check.check))
        for key in self.FOUR:
            src, _ = self.stored(key)
            self.assertIn('declared', (check.trap_problem(self.units, self.recs[key], src, only={'decl'}) or '').replace('called through', 'declared'), key)

    def test_the_running_test_refuses_where_the_junk_reaches_the_answer(self):
        for key, reaches in self.FOUR.items():
            src, o = self.stored(key)
            with tempfile.TemporaryDirectory() as t:
                w = Path(t) / 'w'; check.prepare(o, self.units, self.recs[key], w); o2, _ = check.settle(o, w)
                p = check.junk_problem(o2, self.units, self.recs[key], src, w)
            self.assertEqual(bool(p), reaches, f'{key}: {p}')


if __name__ == '__main__':
    unittest.main(verbosity=2)
