# SPDX-License-Identifier: GPL-2.0-only
"""A3 (0.7.6): an input on which the test program stops answering is one lost answer, and the rest is still asked.
Written with AI assistance (Claude)."""
import stat, sys, tempfile, unittest
from pathlib import Path
from anvil import check

DRIVER = """#!%s
import struct, sys, time
b = open(sys.argv[1], 'rb').read(); n = struct.unpack_from('<I', b)[0]; at = 4; out = open(sys.argv[2], 'w')
for _ in range(n):
    k = struct.unpack_from('<I', b, at)[0]; v = b[at + 4:at + 4 + k]; at += 4 + k
    if v == b'HANG': out.flush(); time.sleep(30)
    if v == b'DIE': out.flush(); sys.exit(3)
    out.write(v.decode() + chr(10))
""" % sys.executable


def driver(folder):
    p = Path(folder) / 'drv_c'; p.write_text(DRIVER); p.chmod(p.stat().st_mode | stat.S_IXUSR); return p


class Lost(unittest.TestCase):
    def test_every_other_input_still_gets_its_answer(self):
        with tempfile.TemporaryDirectory() as T:
            vs = [b'a', b'HANG', b'b', b'c', b'DIE', b'd']
            out, lost = check.answers(driver(T), vs, T, 't', 1)
            self.assertEqual((out, lost), (['a', '!lost', 'b', 'c', '!lost', 'd'], 2))

    def test_nothing_lost_is_one_run(self):
        with tempfile.TemporaryDirectory() as T:
            self.assertEqual(check.answers(driver(T), [b'x', b'y'], T, 't', 5), (['x', 'y'], 0))

    def test_the_last_input_and_too_many(self):
        with tempfile.TemporaryDirectory() as T:
            self.assertEqual(check.answers(driver(T), [b'x', b'DIE'], T, 't', 5), (['x', '!lost'], 1))
            old, check.LOST_MAX = check.LOST_MAX, 2
            try:
                out, lost = check.answers(driver(T), [b'DIE', b'a', b'DIE', b'b', b'c'], T, 't', 5)
            finally:
                check.LOST_MAX = old
            self.assertEqual((out, lost), (['!lost', 'a', '!lost', '!lost', '!lost'], 4))


if __name__ == '__main__':
    unittest.main()
