# SPDX-License-Identifier: GPL-2.0-only
"""The category "unverifiable" (unverifiable.py): separate from weak, a kind and a reason per function, grouped, tried
again under a new version, and sorted afterwards. Needs no corpus and no model.
Written with AI assistance (Claude)."""
import sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


class UnverifiableTests(unittest.TestCase):
    def setUp(self):
        from anvil.store import Store
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.s = Store(Path(self.tmp.name) / 'state')
        self.s.add('a.c::flags', 'new'); self.s.move('a.c::flags', 'exhausted', data=dict(cand='RUST A', oracle='o1', stats={}, route=2), reason='last failure: behaviour')
        self.s.add('b.c::wavers', 'new'); self.s.move('b.c::wavers', 'weak', data=dict(result=dict(rust='RUST B', route=1, attempt=2), oracle='o2', stats={}), reason='the C is no steady judge of this function')
        self.s.add('c.c::fine', 'new'); self.s.move('c.c::fine', 'weak', data=dict(result=dict(rust='RUST C')), reason='tests rejected only 2 of 8 damaged copies')

    def test_it_is_a_state_of_its_own_with_kind_reason_and_origin(self):
        from anvil import unverifiable as U
        self.assertEqual(U.add(self.s, 'a.c::flags', 'processor-state', 'returns the flags register', '0.6.9'), '')
        self.assertIn('unknown kind', U.add(self.s, 'b.c::wavers', 'because', 'x', '0.6.9'))
        self.assertEqual(U.add(self.s, 'b.c::wavers', 'no-steady-c', 'another answer each time', '0.6.9'), '')
        self.assertEqual(self.s.counts(), dict(unverifiable=2, weak=1))
        it = self.s.item('a.c::flags')
        self.assertEqual(it['reason'], 'unverifiable (processor-state): returns the flags register')
        self.assertEqual(it['data']['unverifiable']['from'], dict(state='exhausted', reason='last failure: behaviour'))
        g = U.groups(self.s)
        self.assertEqual({k: [x[0] for x in v] for k, v in g.items()}, {'processor-state': ['a.c::flags'], 'no-steady-c': ['b.c::wavers']})
        self.assertEqual(U.back(self.s, 'a.c::flags'), '')
        it = self.s.item('a.c::flags')
        self.assertEqual((it['state'], it['reason'], 'unverifiable' in it['data']), ('exhausted', 'last failure: behaviour', False))

    def test_a_new_version_puts_them_back_in_line_once_and_sorts_them_afterwards(self):
        from anvil import unverifiable as U
        U.add(self.s, 'a.c::flags', 'processor-state', 'returns the flags register', '0.6.9')
        U.add(self.s, 'b.c::wavers', 'no-steady-c', 'another answer each time', '0.6.9')
        self.assertEqual(U.retry(self.s, '0.6.9'), 0, 'the version that gave up does not try again')
        self.assertEqual(U.retry(self.s, '0.7.0'), 2)
        a, b = self.s.item('a.c::flags'), self.s.item('b.c::wavers')
        self.assertEqual((a['state'], b['state']), ('new', 'new'))
        self.assertEqual(a['data']['again']['cand'], 'RUST A', 'the last answer is judged on a test made anew, no model asked')
        self.assertNotIn('oracle', a['data']['again'])
        self.assertEqual((b['data']['again']['cand'], b['data']['again']['attempt']), ('RUST B', 2))
        self.assertEqual(U.settle(self.s, '0.7.0'), (0, 0, 2), 'still in line: nothing is decided')
        # the run: one gets a real test and passes it, the other ends where it was
        self.s.move('b.c::wavers', 'verified', data=dict(result=dict(rust='RUST B')))
        self.s.move('a.c::flags', 'exhausted', data=dict(cand='RUST A'), reason='last failure: behaviour')
        self.assertEqual(U.settle(self.s, '0.7.0'), (1, 1, 0))
        self.assertEqual(self.s.item('b.c::wavers')['state'], 'verified')
        a = self.s.item('a.c::flags')
        self.assertEqual((a['state'], a['data']['unverifiable']['kind'], a['data']['unverifiable']['method']), ('unverifiable', 'processor-state', '0.7.0'))
        self.assertEqual(U.retry(self.s, '0.7.0'), 0)

    def test_the_name_of_one_night_is_carried_over(self):
        from anvil import unverifiable as U
        self.s.move('a.c::flags', 'untestable', data=dict(cand='RUST A', notest_from=dict(state='exhausted', reason='r')), reason='no possible test: it returns the processor\'s flags register (pushf; pop)')
        self.assertEqual(U.rename(self.s), 1)
        a = self.s.item('a.c::flags')
        self.assertEqual((a['state'], a['data']['unverifiable']['kind'], a['data']['unverifiable']['from']['state']), ('unverifiable', 'processor-state', 'exhausted'))
        self.assertNotIn('notest_from', a['data'])


if __name__ == '__main__':
    unittest.main()
