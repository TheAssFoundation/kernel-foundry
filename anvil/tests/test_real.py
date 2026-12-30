# SPDX-License-Identifier: GPL-2.0-only
"""Recorded inputs (0.6.6, A-REAL1): bytes read in a booted kernel, carried inside an input and laid over the objects the
driver made (real.py; worlddrv.py, `im`). No model, no guest: the "recordings" here are made up. Needs the `lab` corpus.
Written with AI assistance (Claude)."""
import os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = Path(os.environ.get('ANVIL_OUT', ROOT / 'out/anvil'))
HAVE = (OUT / 'corpus/lab/census.jsonl.zst').exists()

UNLOCK = 'arch/x86/kernel/apic/vector.c::unlock_vector_lock'
SYSCORE = 'drivers/base/syscore.c::unregister_syscore'
GOOD = '''extern "C" { static mut __preempt_count: u64; fn preempt_schedule_thunk(); }
#[no_mangle]
pub unsafe extern "C" fn unlock_vector_lock() {
    let p = core::ptr::addr_of_mut!(__preempt_count);
    let v = p.read_volatile().wrapping_sub(1);
    p.write_volatile(v);
    if v == 0 {
        preempt_schedule_thunk();
    }
}
'''


@unittest.skipUnless(HAVE, 'no lab corpus on this machine')
class RealTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from anvil import census, oracle, pool
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        os.environ['ANVIL_KEPT'] = cls.tmp.name + '/kept'
        os.environ['ANVIL_REAL'] = cls.tmp.name + '/real'      # the store's recordings are not the tests'
        cls.units = oracle.Units(OUT / 'corpus/lab', OUT / 'objcache')
        cls.fns = {f['key']: f for f in census.load(OUT / 'corpus/lab')}
        cls.o = {k: pool.make_oracle(cls.units, cls.fns[k], Path(cls.tmp.name) / f'o{i}', k) for i, k in enumerate((UNLOCK, SYSCORE))}
        cls.n = 0

    def ask(self, key, vs):
        from anvil import check
        type(self).n += 1
        w = Path(self.tmp.name) / f'a{self.n}'
        check.prepare(self.o[key], self.units, self.fns[key], w)
        return check._answered(vs, check._closure(self.o[key], self.units, self.fns[key], w), w)[1]

    def good(self, key, n=30):
        o = self.o[key]
        return [(bytes.fromhex(v), e) for v, e in zip(o['tune'], o['tune_expected']) if e != '~'][:n]

    def counter(self, value):
        """A made-up recorded call of unlock_vector_lock: the preempt counter held `value`."""
        from anvil import real
        c = self.o[UNLOCK]['contract']
        p = real.plan(c, self.fns[UNLOCK])
        n = next(n for n in p['nodes'] if n['name'] == '__preempt_count')
        return p, dict(args=[0] * 6, image={str(n['id']): [0xffffffff81419010, value.to_bytes(n['size'], 'little').hex()]})

    def test_a_recording_that_carries_nothing_changes_nothing(self):
        from anvil import real, vectors
        for key in (UNLOCK, SYSCORE):
            p = real.plan(self.o[key]['contract'], self.fns[key])
            self.assertIsInstance(p, dict, p)
            empty = real.image(p, dict(args=[0] * 6, image={}))
            rows = [(v, e) for v, e in self.good(key)]
            ints = any(q['role'] == 'int' for q in p['params'])
            if not ints:      # an integer argument is always part of a recording
                self.assertEqual(self.ask(key, [vectors.with_image(v, empty) for v, _ in rows]), [e for _, e in rows], key)

    def test_the_recorded_bytes_are_what_the_c_sees(self):
        from anvil import real, vectors
        rows = self.good(UNLOCK)
        for value, calls in ((1, 1), (5, 0), (2, 0)):      # a lone enable reaches zero only from 1
            p, hit = self.counter(value)
            got = self.ask(UNLOCK, [vectors.with_image(v, real.image(p, hit)) for v, _ in rows])
            self.assertTrue(all(f' calls={calls}:' in e for e in got), (value, got[:2]))

    def test_an_end_piece_may_follow_a_recording(self):
        from anvil import real, vectors
        c, rows = self.o[UNLOCK]['contract'], self.good(UNLOCK)
        p, hit = self.counter(5)
        vs = [vectors.end(c, vectors.with_image(v, real.image(p, hit)), count=2) for v, _ in rows]      # the end piece puts the counter at 1 after the recording
        self.assertTrue(all(' calls=1:' in e for e in self.ask(UNLOCK, vs)))

    def test_a_damaged_recording_stops_nothing(self):
        from anvil import real, vectors
        p, hit = self.counter(1)
        im = real.image(p, hit)
        v = self.good(UNLOCK)[0][0]
        vs = [v + im[:k] + len(im).to_bytes(4, 'little') + vectors.IM for k in range(len(im))] + [vectors.with_image(v, b'\1' * 5), vectors.with_image(v, b'')]
        self.assertEqual(len(self.ask(UNLOCK, vs)), len(vs))

    def test_kept_and_found_again(self):
        from anvil import real, vectors
        c = self.o[UNLOCK]['contract']
        p, hit = self.counter(1)
        out = Path(self.tmp.name) / 'store'
        self.assertEqual(real.save(out, UNLOCK, p, [hit, hit, self.counter(5)[1]]), 2)      # the same call twice is one
        got = real.load(out, UNLOCK)
        ims = real.images(c, got)
        self.assertEqual(len(ims), 2)
        tune, held = vectors.real(c, '', UNLOCK, ims)
        self.assertTrue(tune and held and all(v.endswith(vectors.IM) for v in tune + held) and not set(tune) & set(held))
        other = dict(got, plan=dict(got['plan'], nodes=[dict(n, size=n['size'] + 8) for n in got['plan']['nodes']]))
        self.assertEqual(real.images(c, other), [], 'objects of another size: the recording does not fit')
        self.assertIsNone(real.load(out, SYSCORE))


    def test_a_result_with_generated_inputs_is_asked_about_recorded_states_too(self):
        from anvil import check, real
        rec = self.fns[UNLOCK]
        w = Path(self.tmp.name) / 'tier'
        check.prepare(self.o[UNLOCK], self.units, rec, w)
        self.assertIsNone(check.recorded(self.o[SYSCORE], self.units, self.fns[SYSCORE], '', w), 'never recorded: no inputs')
        p, one = self.counter(1)
        real.save(OUT, UNLOCK, p, [one, self.counter(5)[1]])
        try:
            vs, exp = check.recorded(self.o[UNLOCK], self.units, rec, GOOD, w)
            self.assertEqual(len(vs), 48)
            self.assertEqual(sorted({e.split(' calls=')[1][0] for e in exp}), ['0', '1'], 'the counter at 1 calls the scheduler, at 5 it does not')
            self.assertEqual(check.check(self.o[UNLOCK], self.units, rec, GOOD, Path(self.tmp.name) / 'off')['stats']['recorded'], 0, 'the tier is off unless asked for')
            os.environ['ANVIL_RECORDED'] = '1'
            v = check.check(self.o[UNLOCK], self.units, rec, GOOD, Path(self.tmp.name) / 'good')
            self.assertTrue(v.passed, v['feedback'][:800])
            self.assertEqual(v['stats']['recorded'], 48)
        finally:
            os.environ.pop('ANVIL_RECORDED', None)
            real._path(OUT, UNLOCK).unlink()


if __name__ == '__main__':
    unittest.main()
