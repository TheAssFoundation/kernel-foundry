# SPDX-License-Identifier: GPL-2.0-only
"""0.6.9: a thin test gets spare bytes (A-THIN1, oracle.thin / oracle.widened); a long account of a failing input still
shows the Rust's side (check.account); a function whose C writes over the test program's own memory no longer loses
an answer (A-PARK1, driver.py). No model. The last three need the `lab` corpus.
Written with AI assistance (Claude)."""
import os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = Path(os.environ.get('ANVIL_OUT', ROOT / 'out/anvil'))
HAVE = (OUT / 'corpus/lab/census.jsonl.zst').exists()
IRQS = 'drivers/base/platform.c::platform_irq_count'
STORE = 'kernel/cpu.c::cpuhp_store_callbacks'


class PlainTests(unittest.TestCase):
    def test_what_a_thin_test_is(self):
        from anvil import oracle
        self.assertTrue(oracle.thin(dict(tune_expected=['0'] * 8 + ['~'] * 2)), 'one answer, a fifth struck')
        self.assertFalse(oracle.thin(dict(tune_expected=['0'] * 19 + ['~'])), 'one answer, but only a twentieth struck')
        self.assertFalse(oracle.thin(dict(tune_expected=['0'] * 4 + ['1'] * 4 + ['~'] * 2)), 'two answers')
        self.assertFalse(oracle.thin(dict(tune_expected=[])))

    def test_a_short_account_is_shown_whole(self):
        from anvil import check
        self.assertEqual(check.account('result: 1', 'result: 2'), '  C original:\n    result: 1\n  your Rust:\n    result: 2')

    def test_a_long_account_still_shows_where_the_rust_parts_from_the_c(self):
        from anvil import check
        w = '\n'.join(['args: a=1'] + [f'call {i}: f({i}) and words enough to make the line long, as real ones are' for i in range(200)] + ['result: 0'])
        h = w.replace('call 150: f(150)', 'call 150: g(150)')
        t = check.account(w, h)
        self.assertLess(len(t), 2000, 'three accounts fit into the 6,000 characters a refusal keeps')
        self.assertIn('args: a=1', t)
        self.assertIn('call 150: f(150)', t.split('C original, from the first line that differs:')[1].split('your Rust')[0])
        self.assertIn('call 150: g(150)', t.split('your Rust, from the first line that differs:')[1])
        self.assertIn('more lines that are the same on both sides', t)


@unittest.skipUnless(HAVE, 'no lab corpus on this machine')
class LabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from anvil import census, oracle
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        os.environ['ANVIL_KEPT'] = cls.tmp.name + '/kept'
        cls.units = oracle.Units(OUT / 'corpus/lab', OUT / 'objcache')
        cls.fns = {f['key']: f for f in census.load(OUT / 'corpus/lab')}

    def build(self, key, name, thin):
        from anvil import context, oracle
        old = os.environ.get('ANVIL_THIN')
        os.environ['ANVIL_THIN'] = thin
        try:
            return oracle.build(self.fns[key], self.units, Path(self.tmp.name) / name, context.original(OUT / 'corpus/lab', self.fns[key]) or '', key=key)
        finally:
            os.environ.pop('ANVIL_THIN') if old is None else os.environ.__setitem__('ANVIL_THIN', old)

    def test_a_walk_over_a_table_gets_more_than_one_entry(self):
        from anvil import oracle
        was, now = self.build(IRQS, 'was', '0'), self.build(IRQS, 'now', '1')
        self.assertTrue(oracle.thin(was), was['stats'])
        self.assertEqual(was['stats']['distinct_outputs'], 1)
        self.assertIn('+room', now['contract']['variant'])
        self.assertGreater(now['stats']['distinct_outputs'], 5, 'the count of interrupts differs from input to input now')
        self.assertGreater(now['stats']['tune_valid'], was['stats']['tune_valid'])
        self.assertEqual(now['stats']['widened_from']['distinct'], 1)
        self.assertFalse((Path(self.tmp.name) / 'now' / 'room').exists(), 'the second build cleans up after itself')

    def test_every_input_has_an_answer_when_the_c_overwrites_the_test_program(self):
        # On some inputs this function writes wildly, also over the descriptor the child reports its crash through:
        # until 0.6.8 that line was lost, the answers were one short and the function was parked.
        from anvil import oracle, vectors
        o = self.build(STORE, 'store', '1')
        work = Path(self.tmp.name) / 'again'; work.mkdir()
        from anvil import check
        check.prepare(o, self.units, self.fns[STORE], work)
        got = oracle.run_driver(work / 'drv_c', work / 'tune.bin', work / 'c.out', len(o['tune']))
        self.assertEqual(len(got), len(o['tune']))
        self.assertNotIn('!lost', got)


if __name__ == '__main__':
    unittest.main()
