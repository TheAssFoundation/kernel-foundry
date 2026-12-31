# SPDX-License-Identifier: GPL-2.0-only
"""0.7.1 (A-KLEE1): inputs found by a solver (anvil/solve.py). The first tests need nothing; the last ones need KLEE
(out/anvil/klee or ANVIL_KLEE) and the `lab` corpus, and are skipped without.
Written with AI assistance (Claude)."""
import os, struct, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = Path(os.environ.get('ANVIL_OUT', ROOT / 'out/anvil'))
from anvil import solve

HAVE = (OUT / 'corpus/lab/census.jsonl.zst').exists() and solve.home(OUT) is not None
DRIVERS = 'drivers/base/platform.c::platform_unregister_drivers'


def one(line):
    text, modelled, none = solve.assembly(line + '\n', tape=True)
    return text, modelled, none


class TextTests(unittest.TestCase):
    def test_only_the_instruction_that_runs_is_read(self):
        alt = '# ALT: oldinstr\\0A771:\\0A\\09ds clflush $0\\0A772:\\0A.pushsection .altinstr_replacement, \\22ax\\22\\0A774:\\0A clflushopt $0\\0A775:\\0A.popsection'
        self.assertEqual(solve.instructions(alt), [('clflush', ['$0'])])
        self.assertEqual(solve.instructions('.pushsection .smp_locks,\\22a\\22\\0A.long 671f - .\\0A.popsection\\0A671:\\0A\\09lock; btsq $1,$0'), [('btsq', ['$1', '$0'])])
        self.assertEqual(solve.instructions(''), [])

    def test_a_counter_is_counted(self):
        text, modelled, none = one('  call void asm "incq $0", "=*m,*m,~{dirflag},~{fpsr},~{flags}"(ptr elementtype(i64) %p, ptr elementtype(i64) %p) #3, !srcloc !9')
        self.assertEqual((modelled, none), (1, {}))
        self.assertIn('load i64, ptr %p', text); self.assertIn('add i64', text); self.assertIn('store i64', text); self.assertNotIn(' asm ', text)

    def test_the_zero_flag_of_a_decrement(self):
        text, modelled, _ = one('  %7 = call i8 asm "decq $0", "=*m,={@cce},*m,~{memory},~{dirflag},~{fpsr},~{flags}"(ptr elementtype(i64) @c, ptr elementtype(i64) @c) #3')
        self.assertEqual(modelled, 1)
        self.assertIn('sub i64', text); self.assertIn('icmp eq i64', text); self.assertRegex(text, r'%7 = add i8 %anv1\.\d+, 0')

    def test_a_bit_test_reads_the_word_the_bit_is_in(self):
        text, modelled, _ = one('  %9 = call i8 asm " btq  $2,$1", "={@ccc},*m,Ir,~{memory},~{dirflag},~{fpsr},~{flags}"(ptr elementtype(i64) %a, i64 %nr) #3')
        self.assertEqual(modelled, 1)
        self.assertIn('ashr i64 %nr, 6', text); self.assertIn('getelementptr i64, ptr %a', text); self.assertIn('%9 = add i8', text)

    def test_compare_and_exchange(self):
        text, modelled, _ = one('  %5 = call { i8, i64 } asm "cmpxchgq $3, $1", "={@ccz},=*m,={ax},r,*m,2,~{memory},~{dirflag},~{fpsr},~{flags}"(ptr elementtype(i64) %m, i64 %new, ptr elementtype(i64) %m, i64 %old) #3')
        self.assertEqual(modelled, 1)
        self.assertIn('icmp eq i64', text); self.assertIn('select i1', text); self.assertIn('%5 = insertvalue { i8, i64 }', text)
        self.assertRegex(text, r'icmp eq i64 %anv1\.\d+, %old')

    def test_the_flags_register_comes_from_the_tape(self):
        text, modelled, _ = one('  %3 = call i64 asm "# __raw_save_flags\\0A\\09pushf ; pop $0", "=r,~{memory},~{dirflag},~{fpsr},~{flags}"() #3')
        self.assertEqual(modelled, 1)
        self.assertIn('call i64 @next()', text); self.assertIn('and i64', text); self.assertIn(', 512', text)

    def test_an_unknown_instruction_gives_any_value(self):
        text, modelled, none = one('  %3 = call i64 asm "fancynew $0", "=r,~{dirflag},~{fpsr},~{flags}"() #3')
        self.assertEqual(modelled, 0); self.assertEqual(list(none), ['fancynew'])
        self.assertIn('call i64 @anvil_num()', text); self.assertNotIn(' asm ', text)

    def test_a_feature_test_reads_the_feature_bit(self):
        t = ('  callbr void asm "# ALT: oldinstr\\0A771:\\0A\\09jmp 6f\\0A772:\\0A.pushsection .altinstr_aux,\\22ax\\22\\0A6:\\0A testb $1, ${2:a}\\0A jnz ${3:l}\\0A jmp ${4:l}\\0A.popsection\\0A", '
             '"i,i,i,!i,!i,~{dirflag},~{fpsr},~{flags}"(i16 117, i8 32, ptr @caps) #5\n          to label %10 [label %11, label %12], !srcloc !7')
        text, modelled, _ = solve.assembly(t + '\n')
        self.assertEqual(modelled, 1)
        self.assertIn('load i8, ptr @caps', text); self.assertIn('br i1', text); self.assertIn('label %11, label %12', text); self.assertNotIn('callbr', text)

    def test_kernel_symbols_get_the_prefix(self):
        ll = solve.prefix('@x = internal global i32 0\n@.str = private constant [3 x i8] c"@y\\00"\ndefine void @f() {\n  call void @llvm.trap()\n  call void @"\\01g"()\n  ret void\n}\nmodule asm ".globl z"')
        self.assertIn('@kc_x = internal', ll); self.assertIn('c"@y\\00"', ll); self.assertIn('@kc_f()', ll); self.assertIn('@llvm.trap()', ll); self.assertIn('@"kc_g"()', ll)
        self.assertNotIn('module asm', ll)
        self.assertIn('@kc_x = global', solve.unhide(ll, ['x']))

    def test_the_text_for_the_older_compiler(self):
        got = solve.older(b'struct s { int n; int a[] __attribute__((__counted_by__(n))); }; x = _Generic(__builtin_counted_by_ref(p->a(1)), void *: 0); __typeof_unqual__(y) z;')
        self.assertEqual(got, b'struct s { int n; int a[] ; }; x = _Generic(((void *)(0 * sizeof &(p->a(1)))), void *: 0); __typeof__(y) z;')

    def test_a_test_file_of_klee_is_read(self):
        with tempfile.TemporaryDirectory() as T:
            obj = lambda n, d: struct.pack('>I', len(n)) + n + struct.pack('>I', len(d)) + d
            (Path(T) / 't.ktest').write_bytes(b'KTEST' + struct.pack('>II', 3, 1) + struct.pack('>I', 4) + b'a.bc' + struct.pack('>II', 0, 0) + struct.pack('>I', 2) + obj(b'any', b'\1' * 8) + obj(b'in', b'hello'))
            self.assertEqual(solve.ktest(Path(T) / 't.ktest'), b'hello')

    def test_the_neighbours_of_an_input(self):
        base = [bytes(range(200)), bytes(200)]
        tune, held = solve.spread({}, 'k', base, sizes=(60, 30))
        self.assertEqual(tune[:2], base); self.assertEqual(len(tune), 60); self.assertFalse(set(tune) & set(held))
        self.assertTrue(all(len(v) == 200 for v in tune + held))
        self.assertEqual((tune, held), solve.spread({}, 'k', base, sizes=(60, 30)), 'the same every time')

    def test_without_klee_nothing_runs(self):
        old = os.environ.get('ANVIL_KLEE'); os.environ['ANVIL_KLEE'] = '0'
        try:
            self.assertIsNone(solve.home(OUT))
        finally:
            os.environ.pop('ANVIL_KLEE') if old is None else os.environ.__setitem__('ANVIL_KLEE', old)


@unittest.skipUnless(HAVE, 'needs KLEE and the corpus `lab`')
class LabTests(unittest.TestCase):
    def test_a_function_without_a_generated_input_gets_the_solvers(self):
        from anvil import census, context, oracle
        units = oracle.Units(OUT / 'corpus/lab', OUT / 'objcache')
        rec = next(f for f in census.load(OUT / 'corpus/lab') if f['key'] == DRIVERS)
        fn = context.original(OUT / 'corpus/lab', rec) or ''
        with tempfile.TemporaryDirectory() as T:
            old = os.environ.get('ANVIL_KLEE'); os.environ['ANVIL_KLEE'] = '0'
            # Since 0.7.5 the walk (tried last) gives this function a test by itself: calls through pointers are
            # followed. The solver is what is tested here, so the walk stays out of the first half.
            walk = os.environ.get('ANVIL_WALK'); os.environ['ANVIL_WALK'] = '0'
            try:
                with self.assertRaises(oracle.Unsupported) as e:
                    oracle.build(rec, units, Path(T) / 'off', fn, key=DRIVERS)
                self.assertIn(oracle.NO_INPUTS, str(e.exception)); self.assertNotIn('solver', str(e.exception))
            finally:
                os.environ.pop('ANVIL_KLEE') if old is None else os.environ.__setitem__('ANVIL_KLEE', old)
                os.environ.pop('ANVIL_WALK') if walk is None else os.environ.__setitem__('ANVIL_WALK', walk)
            o = oracle.build(rec, units, Path(T) / 'on', fn, key=DRIVERS)
        self.assertIn('+solved', o['contract']['variant'])
        self.assertGreaterEqual(o['stats']['tune_valid'], oracle.SOLVED_MIN)
        self.assertIn('solver', o['stats']['inputs_from'])
        self.assertGreater(o['stats']['solver']['inputs'], 0)


if __name__ == '__main__':
    unittest.main()
