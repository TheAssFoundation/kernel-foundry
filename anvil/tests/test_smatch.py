# SPDX-License-Identifier: GPL-2.0-only
"""0.7.1 (A-SM2, A-SM3): values from Smatch as hints (anvil/smatch.py). The first tests need nothing; the last ones need
the `lab` corpus with `anvil smatch build` done, and are skipped without.
Written with AI assistance (Claude)."""
import os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = Path(os.environ.get('ANVIL_OUT', ROOT / 'out/anvil'))
from anvil import smatch

LAB = OUT / 'corpus/lab'
HAVE = (LAB / 'census.jsonl.zst').exists() and (LAB / smatch.FILE).exists()
REC = dict(key='a.c::f', params=[dict(name='n'), dict(name='obj'), dict(name='flags')])
C = dict(variant='world', params=[dict(name='n', role='int', bits=32), dict(name='obj', role='node', node=0), dict(name='flags', role='int', bits=64)],
         world=dict(nodes=[dict(id=0, name='obj', hot=[dict(kind='int', path='count', bits=32, off=8)], ptrs=[dict(path='next', to='node', ref=1, choice=True), dict(path='ops', to='node', ref=2, choice=True)]),
                           dict(id=1, name='obj.next', hot=[dict(kind='int', path='state', bits=8, off=0)], ptrs=[]), dict(id=2, name='obj.ops', hot=[], ptrs=[])]))


class Values(unittest.TestCase):
    def test_value_texts(self):
        self.assertEqual(smatch.ranges('0-10,(-22),s32min-(-1)'), [(0, 10), (-22, -22), (-2 ** 31, -1)])
        self.assertEqual(smatch.ranges('(-34),(-22)'), [(-34, -34), (-22, -22)])
        self.assertEqual(smatch.ranges('4096-ptr_max'), [(4096, 2 ** 64 - 1)])
        self.assertEqual(smatch.ranges('1-33[<= $1]'), [(1, 33)])
        self.assertEqual(smatch.ranges('nonsense'), [])

    def test_an_address_tag_is_never_a_value(self):
        self.assertEqual(smatch.ranges('7093906796778389504'), [])
        self.assertTrue(smatch.tag('7093906796778389504')); self.assertFalse(smatch.tag('21600000'))
        self.assertEqual(smatch.ranges('21600000'), [(21600000, 21600000)])

    def test_anything_and_any_pointer_say_nothing(self):
        self.assertFalse(smatch.says_something(smatch.ranges('s32min-s32max'), 32))
        self.assertFalse(smatch.says_something(smatch.ranges('4096-ptr_max')))
        self.assertFalse(smatch.says_something([]))
        self.assertTrue(smatch.says_something(smatch.ranges('0-2'))); self.assertTrue(smatch.says_something(smatch.ranges('0')))


class Hints(unittest.TestCase):
    ROW = {'in': [[0, '$', ['0-2']], [1, '$', ['4096-ptr_max']], [1, '$->count', ['1', '5']], [1, '$->next', ['7093906796778389504']], [1, '$->ops', ['0']],
                  [1, '$->next->state', ['3']], [1, '$->unnamed', ['9']], [2, '$', ['s64min-s64max']], [7, '$', ['1']]]}

    def test_only_what_the_contract_names_and_only_what_says_something(self):
        h = smatch.callers(C, REC, self.ROW)
        self.assertIn(['int', 'n', [(0, 2)]], h)
        self.assertIn(['hot', 'obj', 'count', [(1, 1), (5, 5)]], h)
        self.assertIn(['hot', 'obj.next', 'state', [(3, 3)]], h)
        self.assertIn(['ptr', 'obj', 'next', 'object'], h)      # an address tag: callers pass an object
        self.assertIn(['ptr', 'obj', 'ops', 'null'], h)
        self.assertEqual(len(h), 5)      # not `flags` (anything), not a field the contract lacks, not a parameter it lacks

    def test_nothing_without_rows_or_without_a_world(self):
        self.assertEqual(smatch.hints(C, REC, None), []); self.assertEqual(smatch.hints(dict(C, world=None), REC, self.ROW), [])

    FACTS = [[10, 'compare', 0, '$', '', '==', '5', 'name=LIMIT'], [11, 'mask', 1, '$->count', '&12', '&', '12', ''], [12, 'null-check', 1, '$->next', '', '!=', '0', ''],
             [13, 'compare', -3, 'helper', '', '>=', '0', 'always-true'], [14, 'compare', 1, '$->count', '>>3', '==', '7', ''], [15, 'case', 2, '$', '', '==', '18446744073709551613', ''],
             [16, 'write', 1, '$->count', '', '=', '0', ''], [17, 'call', -3, 'helper', '', '', '0:$, &1:$->count, text', ''], [18, 'index', 0, '$', '', '<', '4', 'unseen']]

    def test_what_the_code_decides_on(self):
        h = {tuple(x[:-1]): x[-1] for x in smatch.decides(C, REC, {'f': self.FACTS})}
        self.assertEqual(h[('int', 'n')], [[v, v] for v in (0, 3, 4, 5, 6)])      # the value, one less, one more; the array's last and first
        self.assertEqual(h[('hot', 'obj', 'count')], [[0, 0], [4, 4], [8, 8], [12, 12]])      # each flag bit alone; the shifted comparison is left out
        self.assertEqual(h[('ptr', 'obj', 'next')], 'either')
        self.assertEqual(h[('ans',)], [[-1, -1], [0, 0], [1, 1]])      # also where Smatch thinks the answer is always the same
        self.assertEqual(h[('int', 'flags')][1], [18446744073709551613, 18446744073709551613])      # a long number is a number here, not a tag

    def test_both_sources_together(self):
        h = {tuple(x[:-1]): x[-1] for x in smatch.hints(C, REC, dict(self.ROW, f=self.FACTS))}
        self.assertIn([0, 2], h[('int', 'n')]); self.assertIn([5, 5], h[('int', 'n')])
        self.assertEqual(h[('ptr', 'obj', 'next')], 'object?')      # callers always pass an object, the code asks: mostly an object, sometimes NULL
        self.assertEqual(h[('ptr', 'obj', 'ops')], 'null')

    def test_half_of_the_inputs_stay_as_they_are(self):
        self.assertEqual(smatch.HALF, 0.5)

    def test_the_facts_on_the_card(self):
        t = smatch.render({'f': self.FACTS}, dict(REC, file='a.c'))
        for want in ('decides on `n`: == 5 LIMIT (line 10)', 'array of 4 [Smatch never walked this line] (line 18)', 'decides on `obj->next`: NULL or not (line 12)',
                     'decides on `what `helper` returns`: >= 0 (line 13)', 'writes: `obj->count` = 0 (line 16)', '`helper(n, &obj->count, text)` line 17'):
            self.assertIn(want, t)
        self.assertNotIn('always-true', t)

    def test_the_card_says_unproven(self):
        t = smatch.render(dict(self.ROW, ret=[['(-22)', []], ['0', []]]), REC)
        self.assertIn('UNPROVEN', t); self.assertIn('`n` = 0..2', t); self.assertIn('`obj->count` = 1, 5', t); self.assertIn('returns seen: -22; 0', t)
        self.assertNotIn('7093906796778389504', t)
        self.assertEqual(smatch.render(None, REC), ''); self.assertEqual(smatch.render({'in': [[2, '$', ['s64min-s64max']]]}, REC), '')


@unittest.skipUnless(HAVE, 'needs the lab corpus with `anvil smatch build` done')
class Lab(unittest.TestCase):
    def setUp(self):
        os.environ.pop('ANVIL_SMATCH', None)

    def test_the_handoffs_example(self):
        row = smatch.load(LAB)['lib/ratelimit.c::___ratelimit']
        vals = {k: vs for p, k, vs in row['in'] if p == 0}
        self.assertEqual({r for v in vals['$->burst'] for r in smatch.ranges(v)}, {(n, n) for n in (1, 2, 3, 5, 10)})

    def test_the_switch(self):
        os.environ['ANVIL_SMATCH'] = '0'
        try:
            self.assertEqual(smatch.load(LAB), {})
        finally:
            del os.environ['ANVIL_SMATCH']

    def test_inputs_are_added_and_none_taken_away(self):
        """The test of a function is the same with and without Smatch (inputs, answers); the checker has one more stage."""
        from anvil import oracle, census, context, check
        rec = next(f for f in census.load(LAB) if f['key'] == 'lib/ratelimit.c::___ratelimit')
        units, text = oracle.Units(LAB, OUT / 'objcache'), context.original(LAB, rec) or ''
        os.environ['ANVIL_KLEE'] = '0'
        try:
            with tempfile.TemporaryDirectory() as T:
                o = oracle.build_world(rec, units, Path(T) / 'a', text, key=rec['key'])
                os.environ['ANVIL_SMATCH'] = '0'; smatch._loaded.clear()
                plain = oracle.build_world(rec, units, Path(T) / 'b', text, key=rec['key'])
                del os.environ['ANVIL_SMATCH']
                self.assertTrue(o['contract'].get('known'), 'the contract carries the hints'); self.assertFalse(plain['contract'].get('known'))
                for k in ('tune', 'tune_expected', 'held', 'held_expected'):
                    self.assertEqual(o[k], plain[k], k)
                self.assertEqual(check._kept_file(units, rec, o), check._kept_file(units, rec, plain), 'the inputs kept for the function stay its own')
                w = Path(T) / 'c'; w.mkdir(); check.prepare(o, units, rec, w)
                vs, exp = check.known(o, units, rec, text, w)
            self.assertGreaterEqual(len(vs), 100); self.assertFalse({v.hex() for v in vs} & (set(o['tune']) | set(o['held'])))
            self.assertGreater(sum(e != '~' for e in exp), 0, 'the C accepts some of them')
        finally:
            os.environ.pop('ANVIL_KLEE', None); os.environ.pop('ANVIL_SMATCH', None)


if __name__ == '__main__':
    unittest.main()
