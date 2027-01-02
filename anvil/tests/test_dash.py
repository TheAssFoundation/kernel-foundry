# SPDX-License-Identifier: GPL-2.0-only
"""`anvil dash` says how many functions are still being worked on, so a dashboard can tell "pausing" from "paused".
Runs the real command on a throwaway state folder. Needs no corpus and no model.
Written with AI assistance (Claude)."""
import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class DashTests(unittest.TestCase):
    def dash(self, status):
        with tempfile.TemporaryDirectory() as t:
            state = Path(t) / 'state'; state.mkdir()
            (state / 'pause').write_text('')
            (state / 'status.json').write_text(json.dumps(status))
            p = subprocess.run([sys.executable, '-B', '-m', 'anvil', 'dash'], cwd=ROOT, env=dict(os.environ, ANVIL_OUT=t),
                               capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        d = json.loads(p.stdout)
        self.assertNotIn('error', d)
        self.assertTrue(d['paused'])
        return d

    def test_a_fresh_status_passes_the_number_on(self):
        d = self.dash(dict(at=time.time(), running=6))
        self.assertEqual((d['engine'], d['running']), ('running', 6))

    def test_an_old_status_counts_nothing_as_running(self):
        d = self.dash(dict(at=time.time() - 16, running=6))
        self.assertEqual((d['engine'], d['running']), ('not running', 0))


if __name__ == '__main__':
    unittest.main()
