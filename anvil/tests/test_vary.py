# SPDX-License-Identifier: GPL-2.0-only
"""The tier `vary` (0.6.5, A-GEN1): inputs with an end piece for the driver (the preempt counter put where one step
decides, varied bytes where the contract names none, NULL for an argument itself). No model. Needs the `lab` corpus.
Written with AI assistance (Claude)."""
import os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = Path(os.environ.get('ANVIL_OUT', ROOT / 'out/anvil'))
HAVE = (OUT / 'corpus/lab/census.jsonl.zst').exists()

UNLOCK = 'arch/x86/kernel/apic/vector.c::unlock_vector_lock'
SYSCORE = 'drivers/base/syscore.c::unregister_syscore'
GOOD = '''extern "C" { static mut __preempt_count: u64; fn preempt_schedule_thunk(); }
#[no_mangle]
pub unsafe extern "C" fn unlock_vector_lock() {
    let p = core::ptr::addr_of_mut!(__preempt_count);
    let v = p.read_volatile().wrapping_sub(1);
    p.write_volatile(v);
    if v == 0 {
        preempt_schedule_thunk();
    }
}
'''


@unittest.skipUnless(HAVE, 'no lab corpus on this machine')
class VaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from anvil import census, oracle, pool
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        os.environ['ANVIL_KEPT'] = cls.tmp.name + '/kept'      # nothing of a test goes to the store's kept inputs
        cls.units = oracle.Units(OUT / 'corpus/lab', OUT / 'objcache')
        cls.fns = {f['key']: f for f in census.load(OUT / 'corpus/lab')}
        cls.o = {k: pool.make_oracle(cls.units, cls.fns[k], Path(cls.tmp.name) / f'o{i}', k) for i, k in enumerate((UNLOCK, SYSCORE))}
        cls.n = 0

    def ask(self, key, vs):
        """What the C says to these inputs."""
        from anvil import check
        type(self).n += 1
        w = Path(self.tmp.name) / f'a{self.n}'
        check.prepare(self.o[key], self.units, self.fns[key], w)
        return check._answered(vs, check._closure(self.o[key], self.units, self.fns[key], w), w)[1]

    def good(self, key, n=40):
        o = self.o[key]
        return [(bytes.fromhex(v), e) for v, e in zip(o['tune'], o['tune_expected']) if e != '~'][:n]

    def test_a_stored_input_means_what_it_meant(self):
        from anvil import vectors
        for key in (UNLOCK, SYSCORE):
            c, rows = self.o[key]['contract'], self.good(key)
            self.assertFalse(any(v.endswith(vectors.GN) for v, _ in rows))
            self.assertEqual(self.ask(key, [v for v, _ in rows]), [e for _, e in rows], key)
            self.assertEqual(self.ask(key, [vectors.end(c, v) for v, _ in rows]), [e for _, e in rows], 'an end piece that asks for nothing changes nothing')

    def test_the_preempt_counter_is_put_where_one_step_decides(self):
        from anvil import vectors
        c, rows = self.o[UNLOCK]['contract'], self.good(UNLOCK)
        for count, calls in ((1, 0), (2, 1), (3, 0), (4, 0)):      # 0, 1, 0 and 1 with "no reschedule needed": only 1 reaches zero in a lone enable
            got = self.ask(UNLOCK, [vectors.end(c, v, count=count) for v, _ in rows])
            self.assertTrue(all(f' calls={calls}:' in e for e in got), (count, got[:2]))

    def test_a_translation_without_the_reschedule_call(self):
        from anvil import check
        rec = self.fns[UNLOCK]
        v = check.check(self.o[UNLOCK], self.units, rec, GOOD, Path(self.tmp.name) / 'good')
        self.assertTrue(v.passed, v['feedback'][:800])
        self.assertGreater(v['stats']['varied'], 100)
        bad = GOOD.replace('        preempt_schedule_thunk();\n', '')
        self.assertFalse(check.check(self.o[UNLOCK], self.units, rec, bad, Path(self.tmp.name) / 'bad').passed)
        # asked the tier's inputs alone, the faulty one differs on a good share of them: they are made to get there
        type(self).n += 1
        w = Path(self.tmp.name) / f'v{self.n}'
        check.prepare(self.o[UNLOCK], self.units, rec, w)
        vs, exp = check.vary(self.o[UNLOCK], self.units, rec, GOOD, w, {e: [x] for x, e in self.good(UNLOCK)})
        self.assertGreater(sum(' calls=1:' in e for e in exp), len(exp) // 5, 'the scheduler is called on a fifth of the inputs at least')

    def test_null_for_the_argument_itself_is_for_the_c_to_judge(self):
        from anvil import vectors
        c, rows = self.o[SYSCORE]['contract'], self.good(SYSCORE, 10)
        self.assertEqual(set(self.ask(SYSCORE, [vectors.end(c, v, null=0) for v, _ in rows])), {'~'}, 'the C reads through its argument: NULL is outside the contract')

    def test_varied_bytes_do_not_change_what_a_right_function_does(self):
        from anvil import vectors
        from anvil.tests.test_world import UNREGISTER
        from anvil import check
        c, rows = self.o[SYSCORE]['contract'], self.good(SYSCORE, 20)
        nn = len(c['world']['nodes'])
        got = self.ask(SYSCORE, [vectors.end(c, v, nodes={k: 7 + k for k in range(nn)}) for v, _ in rows])
        self.assertNotIn('~', got)
        v = check.check(self.o[SYSCORE], self.units, self.fns[SYSCORE], UNREGISTER, Path(self.tmp.name) / 'sys')
        self.assertTrue(v.passed, v['feedback'][:800])
        self.assertGreater(v['stats']['varied'], 100)

    def test_the_same_inputs_every_time(self):
        from anvil import vectors
        c = self.o[SYSCORE]['contract']
        a, b = vectors.varied(c, UNLOCK, 'k'), vectors.varied(c, UNLOCK, 'k')
        self.assertEqual(a, b)
        self.assertGreater(sum(v.endswith(vectors.GN) for v in a), len(a) // 2)
        self.assertEqual(vectors.varied(dict(c, world=None), '', 'k'), [], 'only a function with a world has the tier')


if __name__ == '__main__':
    unittest.main()
