# SPDX-License-Identifier: GPL-2.0-only
"""An input in words and back (written.py), and the tier in which a model writes whole inputs (telling.py, A-WKIN2).
The model here is a function that returns a fixed answer. Needs the `lab` corpus. Written with AI assistance (Claude)."""
import json, os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = Path(os.environ.get('ANVIL_OUT', ROOT / 'out/anvil'))
HAVE = (OUT / 'corpus/lab/census.jsonl.zst').exists()
UNLOCK = 'arch/x86/kernel/apic/vector.c::unlock_vector_lock'
SYSCORE = 'drivers/base/syscore.c::unregister_syscore'
NET16 = 'include/net/netlink.h::nla_put_net16'


class Says:
    """A provider that answers every question with the same text and keeps the question."""
    def __init__(self, text):
        self.text, self.asked = text, []

    def ask(self, prompt, model, meta):
        self.asked.append(prompt)
        return self.text


@unittest.skipUnless(HAVE, 'no lab corpus on this machine')
class WrittenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from anvil import census, oracle, pool
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        os.environ['ANVIL_KEPT'] = cls.tmp.name + '/kept'
        cls.units = oracle.Units(OUT / 'corpus/lab', OUT / 'objcache')
        cls.fns = {f['key']: f for f in census.load(OUT / 'corpus/lab')}
        cls.o = {k: pool.make_oracle(cls.units, cls.fns[k], Path(cls.tmp.name) / f'o{i}', k) for i, k in enumerate((UNLOCK, SYSCORE, NET16))}
        cls.n = 0

    def ask(self, key, vs):
        from anvil import check
        type(self).n += 1
        w = Path(self.tmp.name) / f'a{self.n}'
        check.prepare(self.o[key], self.units, self.fns[key], w)
        return check._answered(vs, check._closure(self.o[key], self.units, self.fns[key], w), w)[1]

    def test_every_input_splits_and_joins_to_the_same_bytes(self):
        from anvil import written, vectors
        for key, o in self.o.items():
            c = o['contract']
            for v in [bytes.fromhex(x) for x in o['tune'][:200]] + vectors.varied(c, '', key, n=40):
                ps = written.parts(c, v)
                self.assertIsNotNone(ps, key)
                self.assertEqual(written.join(ps), v)
                self.assertEqual(written.edit(c, v, {}), (v, []))
            self.assertIsNone(written.parts(c, bytes.fromhex(o['tune'][0]) + b'x'), 'one byte too many is no input')
            self.assertIsNone(written.parts(c, bytes.fromhex(o['tune'][0])[:-1]))

    def test_a_named_part_is_set_and_read_back(self):
        from anvil import written
        c = self.o[UNLOCK]['contract']
        v = bytes.fromhex(self.o[UNLOCK]['tune'][0])
        e, bad = written.edit(c, v, {'__preempt_count.value': '0x1', 'return 0': -5, 'no such name': 3})
        self.assertEqual(bad, ['no such name'])
        d = written.describe(c, e)
        self.assertIn('__preempt_count.value = 1', d)
        self.assertIn('return 0 = -5', d)
        self.assertEqual(len(e), len(v))
        self.assertIn('__preempt_count.value', written.names(c, v))
        e, bad = written.edit(c, v, {'return 1': None, 'return 2': 'ERR 12', 'return 3': 'err'})
        self.assertEqual(bad, [])
        d = written.describe(c, e)
        self.assertIn('return 1 = NULL', d)
        self.assertIn('return 2 = ERR 12', d)
        self.assertIn('return 3 = ERR 12', d)
        self.assertEqual(written.edit(c, e, {})[0], e)

    def test_the_c_answers_what_was_written(self):
        from anvil import written
        c = self.o[UNLOCK]['contract']
        rows = [bytes.fromhex(x) for x in self.o[UNLOCK]['tune'][:30]]
        one = self.ask(UNLOCK, [written.edit(c, v, {'__preempt_count.value': 1})[0] for v in rows])
        two = self.ask(UNLOCK, [written.edit(c, v, {'__preempt_count.value': 2})[0] for v in rows])
        self.assertTrue(all(' calls=1:' in e for e in one), one[:2])
        self.assertTrue(all(' calls=0:' in e for e in two), two[:2])

    def test_null_for_a_pointer_and_for_an_argument(self):
        from anvil import written, vectors
        c = self.o[SYSCORE]['contract']
        v = [bytes.fromhex(x) for x, e in zip(self.o[SYSCORE]['tune'], self.o[SYSCORE]['tune_expected']) if e != '~'][0]
        e, bad = written.edit(c, v, {'arg syscore': None})
        self.assertEqual(bad, [])
        self.assertTrue(e.endswith(vectors.GN))
        self.assertEqual(self.ask(SYSCORE, [e]), ['~'])
        self.assertEqual(written.edit(c, e, {})[0], e, 'the end piece stays')

    def test_a_model_that_writes_inputs(self):
        from anvil import telling, check
        o, rec = self.o[UNLOCK], self.fns[UNLOCK]
        says = Says('Here: ' + json.dumps(dict(inputs=[dict(set={'__preempt_count.value': 1}, why='reaches zero'), dict(set={'__preempt_count.value': 2, 'bogus': 1}), dict(set={'only bogus': 1})])))
        note = {}
        tier = telling.wrote(says, 'model', 'void unlock_vector_lock(void) { preempt_enable(); }', note)
        type(self).n += 1
        w = Path(self.tmp.name) / f't{self.n}'
        check.prepare(o, self.units, rec, w)
        vs, exp = tier(o, self.units, rec, 'fn x() {}', w, [(0, 'fn x() { }')])
        self.assertEqual(note['sets'], 3)
        self.assertEqual(note['refused_names'], ['bogus', 'only bogus'])
        self.assertTrue(any(' calls=1:' in e for e in exp) and any(' calls=0:' in e for e in exp))
        self.assertIn('`__preempt_count.value`', says.asked[0])
        self.assertIn('preempt_enable', says.asked[0])
        self.assertIsNone(tier(o, self.units, rec, 'fn x() {}', w, []), 'no copy alive, no question')
        self.assertEqual(len(says.asked), 1)
        self.assertEqual(telling.parse2('no json here'), [])

    def test_the_control_writes_as_many_without_a_model(self):
        from anvil import telling, check
        o, rec = self.o[SYSCORE], self.fns[SYSCORE]
        note = {}
        type(self).n += 1
        w = Path(self.tmp.name) / f't{self.n}'
        check.prepare(o, self.units, rec, w)
        got = telling.control2(note)(o, self.units, rec, '', w, [(0, '')])
        self.assertEqual(note['sets'], 12)
        self.assertTrue(got and len(got[0]) == len(got[1]) == note['made'])


if __name__ == '__main__':
    unittest.main()
