# SPDX-License-Identifier: GPL-2.0-only
"""The helper processes: what comes back, what a fault looks like, and what a dead helper costs."""
import os, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = Path(os.environ.get('ANVIL_OUT', ROOT / 'out/anvil'))
HAVE = (OUT / 'corpus/lab/census.jsonl.zst').exists()


@unittest.skipUnless(HAVE, 'no lab corpus on this machine')
class PoolTests(unittest.TestCase):
    def test_same_answers_same_faults_and_a_dead_helper(self):
        import multiprocessing, signal, tempfile
        from anvil import census, oracle, pool
        from anvil.engine import Transient, Unsupported, signature
        units = oracle.Units(OUT / 'corpus/lab', OUT / 'objcache')
        fns = {f['key']: f for f in census.load(OUT / 'corpus/lab')}
        key = 'lib/math/int_pow.c::int_pow'
        src = (Path(__file__).parent / 'replay/int_pow.rs').read_text()
        with tempfile.TemporaryDirectory() as t:
            t = Path(t); far, here = pool.Pool(units, 2), pool.Here(units)
            self.addCleanup(far.close)
            a, b = far('oracle', fns[key], t / 'a', key), here('oracle', fns[key], t / 'b', key)
            self.assertEqual(a, b)
            va, vb = far('check', fns[key], t / 'c', a, src, 8), here('check', fns[key], t / 'd', b, src, 8)
            self.assertTrue(va.passed); self.assertEqual(va, vb)
            with self.assertRaises(Unsupported):
                far('oracle', next(f for f in fns.values() if f['va']), t / 'e', 'x')
            with self.assertRaises(pool.HelperBug) as e:
                far('oracle', dict(name='x'), t / 'f', 'x')
            self.assertRegex(signature(e.exception), r'^KeyError@pool\.py:'); self.assertIn('Traceback', str(e.exception))
            for p in list(far.ex._processes.values()):
                os.kill(p.pid, signal.SIGKILL)
            with self.assertRaises(Transient):
                far('oracle', fns[key], t / 'g', key)
            self.assertEqual(far('oracle', fns[key], t / 'h', key), b, 'the next one gets a new helper')


if __name__ == '__main__':
    unittest.main()
