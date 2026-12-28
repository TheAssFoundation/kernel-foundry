# SPDX-License-Identifier: GPL-2.0-only
"""The store's blobs. Needs no corpus and no model."""
import sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


class StoreTests(unittest.TestCase):
    def test_an_empty_blob_left_by_a_power_cut_is_written_again(self):
        from anvil.store import Store
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / 'state')
            h = store.put('what the C answered')
            p = store.root / 'cas' / h[:2] / (h + '.zst')
            p.write_bytes(b'')                       # the file got its name, its contents never reached the drive
            with self.assertRaises(Exception):
                store.get(h)
            self.assertEqual(store.put('what the C answered'), h)
            self.assertEqual(store.get(h), b'what the C answered')
            self.assertEqual([x.name for x in p.parent.iterdir()], [p.name])    # no temporary file left

    def test_another_jobs_own_limit_does_not_hold_anvil_back(self):
        from anvil.commands import _memory
        mem = lambda avail: f'MemTotal:       64000000 kB\nMemAvailable:   {avail} kB\n'
        psi = lambda full: f'some avg10=20.00 avg60=1.00 avg300=1.00 total=1\nfull avg10={full} avg60=1.00 avg300=1.00 total=1\n'
        self.assertEqual(_memory(mem(28_000_000), psi('12.65')), (None, ''))          # a small sandbox stalls, 28 GiB free
        self.assertEqual(_memory(mem(9_000_000), psi('12.65'))[0], 1)                 # the machine itself is short
        self.assertEqual(_memory(mem(9_000_000), psi('0.00')), (None, ''))
        self.assertEqual(_memory(mem(3_000_000), psi('0.00'))[0], 0)
        self.assertEqual(_memory(mem(28_000_000), ''), (None, ''))

    def test_weak_because_the_c_wavers_says_so(self):
        from anvil.pipeline import weak_reason
        self.assertEqual(weak_reason(dict(killed=2, mutants=8, tune=100, held=50, unstable=3)), 'tests rejected only 2 of 8 damaged copies')
        why = weak_reason(dict(killed=8, mutants=8, tune=108, held=71, unstable=1872))
        self.assertIn('different answer on a second run for 1872 inputs', why)
        self.assertIn('rejected 8 of 8', why)
        self.assertNotIn('only 8 of 8', why)


if __name__ == '__main__':
    unittest.main()
