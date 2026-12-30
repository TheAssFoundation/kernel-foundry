# SPDX-License-Identifier: GPL-2.0-only
"""Spare bytes around objects (0.6.6, A-WORLD2): the contract `world+room`, tried when the C runs cleanly on no input
otherwise because it reaches outside what the contract thinks an object is. No model. Needs the `lab` corpus.
Written with AI assistance (Claude)."""
import os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = Path(os.environ.get('ANVIL_OUT', ROOT / 'out/anvil'))
HAVE = (OUT / 'corpus/lab/census.jsonl.zst').exists()

# container_of(head, struct callchain_cpus_entries, rcu_head), then entries->cpu_entries[cpu]: the array lies behind
# the 16 bytes of `head`, which is all the contract sees.
RELEASE = 'kernel/events/callchain.c::release_callchain_buffers_rcu'
UNLOCK = 'arch/x86/kernel/apic/vector.c::unlock_vector_lock'
GOOD = '''use core::ffi::c_void;
extern "C" { fn kfree(p: *const c_void); }
#[no_mangle]
pub unsafe extern "C" fn release_callchain_buffers_rcu(head: *mut u8) {
    let first = (head.add(16) as *const *const c_void).read_unaligned();
    kfree(first);
    kfree(head as *const c_void);
}
'''


@unittest.skipUnless(HAVE, 'no lab corpus on this machine')
class RoomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from anvil import census, oracle, pool
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        os.environ['ANVIL_KEPT'] = cls.tmp.name + '/kept'
        cls.units = oracle.Units(OUT / 'corpus/lab', OUT / 'objcache')
        cls.fns = {f['key']: f for f in census.load(OUT / 'corpus/lab')}
        cls.o = pool.make_oracle(cls.units, cls.fns[RELEASE], Path(cls.tmp.name) / 'o', RELEASE)

    def test_the_function_has_inputs_now(self):
        c, st = self.o['contract'], self.o['stats']
        self.assertTrue(c['variant'].startswith('world+room'), c['variant'])
        self.assertGreaterEqual(st['tune_valid'], 150)
        self.assertGreater(st['distinct_outputs'], 1, 'with spare bytes that are always zero every input would give one answer')
        mine = [n for n in c['world']['nodes'] if not n.get('sym') and n['kind'] != 'str']
        self.assertTrue(mine and all(n['lead'] >= 64 and n['room'] == 2 * n['lead'] for n in mine))
        self.assertTrue(all('lead' not in n for n in c['world']['nodes'] if n.get('sym')), "the kernel's own variables keep their size")

    def test_a_function_that_needs_no_room_gets_none(self):
        from anvil import pool
        o = pool.make_oracle(self.units, self.fns[UNLOCK], Path(self.tmp.name) / 'u', UNLOCK)
        self.assertNotIn('room', o['contract']['variant'])
        self.assertTrue(all('lead' not in n for n in o['contract']['world']['nodes']))

    def test_an_offset_into_the_spare_bytes_is_judged(self):
        from anvil import check
        rec = self.fns[RELEASE]
        v = check.check(self.o, self.units, rec, GOOD, Path(self.tmp.name) / 'good')
        self.assertTrue(v.passed, v['feedback'][:1200])
        for label, bad in (('the next word', GOOD.replace('head.add(16)', 'head.add(24)')), ('never freed', GOOD.replace('    kfree(first);\n', ''))):
            self.assertFalse(check.check(self.o, self.units, rec, bad, Path(self.tmp.name) / label.replace(' ', '_')).passed, label)

    def test_the_roomy_contract_is_bounded(self):
        from anvil import world
        nodes = [dict(id=i, name=f'n{i}', size=64, kind='rec') for i in range(200)] + [dict(id=200, name='g', size=8, kind='rec', sym='g'), dict(id=201, name='s', size=64, kind='str')]
        c = world.roomy(dict(variant='world+deep+calm', world=dict(nodes=nodes)))
        self.assertEqual(c['variant'], 'world+room+deep+calm')
        self.assertLessEqual(sum(n.get('lead', 0) + n.get('room', 0) for n in c['world']['nodes']), world.SPARE)
        self.assertTrue('lead' not in c['world']['nodes'][200] and 'lead' not in c['world']['nodes'][201])
        self.assertIsNone(world.roomy(dict(variant='world', world=dict(nodes=nodes[200:]))))


if __name__ == '__main__':
    unittest.main()
