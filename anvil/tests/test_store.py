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


if __name__ == '__main__':
    unittest.main()
