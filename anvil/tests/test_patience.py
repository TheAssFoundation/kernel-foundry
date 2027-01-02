# SPDX-License-Identifier: GPL-2.0-only
"""The long pass (patience.py): limits, the list of hangs, and what a test program that never answers becomes.
Written with AI assistance (Claude)."""
import json, os, stat, tempfile, unittest
from pathlib import Path
from anvil import patience, oracle


class Env:
    def __init__(self, **kv): self.kv = kv
    def __enter__(self):
        self.old = {k: os.environ.get(k) for k in self.kv}
        for k, v in self.kv.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    def __exit__(self, *a):
        for k, v in self.old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def program(folder, name, body):
    p = Path(folder) / name
    p.write_text('#!/bin/sh\n' + body + '\n'); p.chmod(p.stat().st_mode | stat.S_IXUSR)
    return p


class Limits(unittest.TestCase):
    def test_off_nothing_changes(self):
        with Env(ANVIL_PATIENT=None):
            self.assertEqual((patience.seconds(), patience.limit(60), patience.limit(600), patience.factor(40)), (0, 60, 600, 1))
        with Env(ANVIL_PATIENT='0'):
            self.assertEqual(patience.limit(25), 25)

    def test_on_every_limit_is_the_long_one_and_counts_grow_with_the_clock(self):
        with Env(ANVIL_PATIENT='1'):
            self.assertEqual((patience.seconds(), patience.limit(25), patience.limit(600), patience.factor(40), patience.factor(45)), (1800, 1800, 1800, 45, 40))
        with Env(ANVIL_PATIENT='90'):
            self.assertEqual((patience.limit(60), patience.limit(600)), (90, 600), 'never shorter than it was')


class Hangs(unittest.TestCase):
    def test_a_c_program_that_never_answers_is_a_hang_with_a_name_not_a_lost_answer(self):
        with tempfile.TemporaryDirectory() as T, Env(ANVIL_PATIENT='2', ANVIL_HANGS=str(Path(T) / 'hangs.jsonl')):
            patience.about('a/b.c::f')
            exe = program(T, 'drv_c', 'echo 1 > "$2"; sleep 30')
            with self.assertRaises(oracle.Unsupported) as e:
                oracle.run_driver(exe, Path(T) / 'v.bin', Path(T) / 'o', 3, timeout=1)
            self.assertIn('hangs in the C test program (input 2 of 3', str(e.exception))
            rows = patience.hangs()
            self.assertEqual([(r['key'], r['step'], r['limit']) for r in rows], [('a/b.c::f', 'C test program', 2)])
            self.assertIn('input 2 of 3', rows[0]['holding'])

    def test_a_translation_that_never_answers_is_listed_and_judged_as_ever(self):
        with tempfile.TemporaryDirectory() as T, Env(ANVIL_PATIENT='2', ANVIL_HANGS=str(Path(T) / 'hangs.jsonl')):
            exe = program(T, 'drv_rs', 'echo 1 > "$2"; sleep 30')
            self.assertEqual(oracle.run_driver(exe, Path(T) / 'v.bin', Path(T) / 'o', 3, timeout=1), ['1', '!lost', '!lost'])
            self.assertEqual([r['step'] for r in patience.hangs()], ['Rust test program'])

    def test_a_damaged_copy_keeps_its_short_limit_and_is_no_hang(self):
        with tempfile.TemporaryDirectory() as T, Env(ANVIL_PATIENT='30', ANVIL_HANGS=str(Path(T) / 'hangs.jsonl')):
            exe = program(T, 'drv_m', 'sleep 30')
            self.assertEqual(oracle.run_driver(exe, Path(T) / 'v.bin', Path(T) / 'o', 2, timeout=1, patient=False), ['!lost', '!lost'])
            self.assertEqual(patience.hangs(), [])

    def test_with_the_pass_off_a_timeout_is_what_it_was(self):
        with tempfile.TemporaryDirectory() as T, Env(ANVIL_PATIENT=None, ANVIL_HANGS=str(Path(T) / 'hangs.jsonl')):
            exe = program(T, 'drv_c', 'sleep 30')
            self.assertEqual(oracle.run_driver(exe, Path(T) / 'v.bin', Path(T) / 'o', 2, timeout=1), ['!lost', '!lost'])
            self.assertEqual(patience.hangs(), [])


if __name__ == '__main__':
    unittest.main()
