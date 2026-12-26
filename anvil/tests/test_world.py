# SPDX-License-Identifier: GPL-2.0-only
"""Functions with a world (world.py): kernel state, objects behind pointers, recorded calls. Hand-written translations, right
ones and wrong ones; no model. Needs the `lab` corpus."""
import os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = Path(os.environ.get('ANVIL_OUT', ROOT / 'out/anvil'))
HAVE = (OUT / 'corpus/lab/census.jsonl.zst').exists()

UNREGISTER = '''extern "C" { static mut syscore_lock: [u8; 16]; fn mutex_lock(a: *mut u8); fn mutex_unlock(a: *mut u8); }
#[no_mangle]
pub unsafe extern "C" fn unregister_syscore(syscore: *mut u8) {
    let l = core::ptr::addr_of_mut!(syscore_lock) as *mut u8;
    mutex_lock(l);
    let next = (syscore as *mut *mut u8).read();
    let prev = (syscore.add(8) as *mut *mut u8).read();
    (next.add(8) as *mut *mut u8).write(prev);
    (prev as *mut *mut u8).write_volatile(next);
    (syscore as *mut u64).write(0xdead000000000100);
    (syscore.add(8) as *mut u64).write(0xdead000000000122);
    mutex_unlock(l);
}
'''
NET16 = '''extern "C" { fn nla_put(a0: *mut u8, a1: i32, a2: i32, a3: *const u8) -> i32; }
#[no_mangle]
pub unsafe extern "C" fn nla_put_net16(skb: *mut u8, attrtype: i32, value: u16) -> i32 {
    let tmp: u16 = value;
    nla_put(skb, attrtype | (1 << 14), 2, &tmp as *const u16 as *const u8)
}
'''
TIMER = '''extern "C" { static mut no_timer_check: i32; }
#[no_mangle]
pub unsafe extern "C" fn notimercheck(s: *mut u8) -> i32 {
    core::ptr::addr_of_mut!(no_timer_check).write(1);
    1
}
'''

CMOS = '''extern "C" { fn mc146818_get_time(a0: *mut u8, a1: i32) -> i32; fn rtc_tm_to_time64(a0: *mut u8) -> i64; }
#[no_mangle]
pub unsafe extern "C" fn mach_get_cmos_time(now: *mut u8) {
    let mut tm = [0i32; 9];
    let tv_sec = now as *mut i64;
    let tv_nsec = now.wrapping_add(8) as *mut i64;
    if mc146818_get_time(core::ptr::addr_of_mut!(tm) as *mut u8, 1000) != 0 {
        tv_nsec.write(0);
        tv_sec.write(0);
        return;
    }
    tv_sec.write(rtc_tm_to_time64(core::ptr::addr_of_mut!(tm) as *mut u8));
    tv_nsec.write(0);
}
'''


@unittest.skipUnless(HAVE, 'no lab corpus on this machine')
class WorldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from anvil import census, oracle
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.units = oracle.Units(OUT / 'corpus/lab', OUT / 'objcache')
        cls.fns = {f['key']: f for f in census.load(OUT / 'corpus/lab')}
        cls.oracles, cls.n = {}, 0

    def oracle(self, key):
        from anvil import pool
        if key not in self.oracles:
            type(self).n += 1
            self.oracles[key] = pool.make_oracle(self.units, self.fns[key], Path(self.tmp.name) / f'o{self.n}', key)
        return self.oracles[key]

    def judge(self, key, src):
        from anvil import check
        type(self).n += 1
        return check.check(self.oracle(key), self.units, self.fns[key], src, Path(self.tmp.name) / f'c{self.n}')

    def refuse(self, key, good, *edits):
        """The good translation passes; each edit of it does not."""
        v = self.judge(key, good)
        self.assertTrue(v.passed, v['feedback'][:1500])
        for a, b in edits:
            self.assertEqual(good.count(a), 1, a)
            w = self.judge(key, good.replace(a, b))
            self.assertFalse(w.passed, f'accepted although {a!r} became {b!r}')
            self.assertIn(w['stage'], ('behaviour', 'held-out'), w['feedback'][:600])
        return v

    def test_data_the_kernel_puts_in_sections_of_its_own_is_state(self):
        from anvil.oracle import writable
        for sec in ('.data', '.bss', '.init.data', '.ref.data', '.data..ro_after_init', '.data..read_mostly', '.data.jiffies', '.bss.count'):
            self.assertTrue(writable(sec), sec)        # each of these held a variable that was never compared before 0.5.0
        for sec in ('.rodata', '.text.f', '.data.rel.ro.ops', '.init.text', '.discard.annotate_data'):
            self.assertFalse(writable(sec), sec)

    def test_calls_are_compared_with_order_and_memory(self):
        unlock = '    mutex_unlock(l);\n'
        v = self.refuse('drivers/base/syscore.c::unregister_syscore', UNREGISTER,
                        (unlock, ''),                                                        # forgets the unlock
                        ('    mutex_lock(l);\n', '    mutex_unlock(l);\n    mutex_lock(l);\n'),   # one call too many
                        ('mutex_lock(l);\n', 'mutex_lock(l.add(8));\n'),                     # another lock
                        ('0xdead000000000122', '0xdead000000000100'))                        # wrong value in memory
        self.assertTrue(v['stats']['strong'])
        early = UNREGISTER.replace(unlock, '').replace('    let next =', unlock + '    let next =')
        self.assertFalse(self.judge('drivers/base/syscore.c::unregister_syscore', early).passed, 'the same calls, but the list is changed after the unlock')

    def test_a_local_variable_handed_to_a_call_is_compared(self):
        self.refuse('include/net/netlink.h::nla_put_net16', NET16, ('= value;', '= value.wrapping_add(1);'), ('1 << 14', '1 << 13'), (', 2, &', ', 4, &'))

    def test_kernel_variables_are_output(self):
        self.refuse('arch/x86/kernel/apic/io_apic.c::notimercheck', TIMER, ('.write(1);', '.write(2);'), ('    core::ptr::addr_of_mut!(no_timer_check).write(1);\n', ''))

    def test_a_word_that_holds_one_is_not_a_word_that_holds_zero(self):
        """Until 0.5.1 the hash of an object took a word of 0 and a word of 1 for the same: `tv_sec = 1` where the C stores 0 matched
        on all 2,200 stored inputs, and only a fuzzer input on which the record was zero before the call told them apart."""
        key = 'arch/x86/kernel/rtc.c::mach_get_cmos_time'
        self.assertTrue(self.judge(key, CMOS).passed)
        for a, b in (('        tv_sec.write(0);\n        return;', '        tv_sec.write(1);\n        return;'), ('        tv_nsec.write(0);\n        tv_sec.write(0);', '        tv_nsec.write(1);\n        tv_sec.write(0);')):
            self.assertEqual(CMOS.count(a), 1, a)
            w = self.judge(key, CMOS.replace(a, b))
            self.assertFalse(w.passed, f'accepted although {a!r} became {b!r}')
            self.assertRegex(w['feedback'], r'^\d+ of \d+ test inputs', 'the stored inputs must see it, not a lucky extra one')
            self.assertGreater(w['failed'], 100)

    def test_two_symbols_of_one_file(self):
        """Until 0.5.0 the second one was reported as `needs x, which its unit does not emit`: 3,855 functions."""
        from anvil import oracle
        from anvil.engine import Unsupported
        rec = self.fns['drivers/base/component.c::component_master_del']
        w = Path(self.tmp.name) / 'two'; w.mkdir()
        (w / 'd.c').write_text(f'extern void*const kc_{oracle.ENTRY}{rec["name"]};void*volatile s;int main(void){{s=kc_{oracle.ENTRY}{rec["name"]};return 0;}}\n')
        try:
            oracle.Closure(self.units, rec, w).resolve(w / 'd.c')
        except Unsupported as e:
            self.assertNotIn('does not emit', str(e))

    def test_lists_have_entries(self):
        o = self.oracle('drivers/base/component.c::component_master_del')
        self.assertTrue([n for n in o['contract']['world']['nodes'] if n.get('lists')])

    def test_a_callback_gets_the_middle_of_its_object(self):
        o = self.oracle('kernel/events/core.c::free_event_rcu')
        p = o['contract']['params'][0]
        self.assertEqual((p['member'], p['cname']), ('callback_head', 'struct perf_event')); self.assertGreater(p['at'], 0)

    def test_privileged_instructions_are_recorded(self):
        key = 'arch/x86/kernel/io_delay.c::native_io_delay'
        o = self.oracle(key)
        self.assertGreater(o['stats']['distinct_outputs'], 1)

    def test_the_same_inputs_every_time(self):
        from anvil import pool
        key = 'drivers/base/syscore.c::unregister_syscore'
        a, b = self.oracle(key), pool.make_oracle(self.units, self.fns[key], Path(self.tmp.name) / 'same', key)
        self.assertEqual((a['tune'], a['tune_expected'], a['held_expected']), (b['tune'], b['tune_expected'], b['held_expected']))


if __name__ == '__main__':
    unittest.main()
