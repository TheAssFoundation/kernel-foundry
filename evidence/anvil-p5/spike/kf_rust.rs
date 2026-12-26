// SPDX-License-Identifier: GPL-2.0
#![no_std]
#![allow(warnings, unused, non_snake_case, non_camel_case_types, non_upper_case_globals, unused_unsafe, unsafe_op_in_unsafe_fn, unreachable_pub, missing_docs, static_mut_refs)]
#![allow(clippy::all)]
/* kernel/time/time.c::jiffies64_to_msecs */
mod f0 {
#[no_mangle]
pub unsafe extern "C" fn jiffies64_to_msecs(j: u64) -> u64 {
    (1000u64 / 250u64).wrapping_mul(j)
}

}
/* kernel/time/time.c::jiffies64_to_nsecs */
mod f1 {
#[no_mangle]
pub unsafe extern "C" fn jiffies64_to_nsecs(j: u64) -> u64 {
    (1000000000u64 / 250u64).wrapping_mul(j)
}

}
/* kernel/time/time.c::clock_t_to_jiffies */
mod f2 {
#[no_mangle]
pub unsafe extern "C" fn clock_t_to_jiffies(x: u64) -> u64 {
    if x >= (!0u64 / 250).wrapping_mul(100) {
        return !0u64;
    }
    div_u64(x.wrapping_mul(250), 100)
}

#[inline]
unsafe fn div_u64_rem(dividend: u64, divisor: u32, remainder: *mut u32) -> u64 {
    *remainder = (dividend % (divisor as u64)) as u32;
    dividend / (divisor as u64)
}

#[inline]
unsafe fn div_u64(dividend: u64, divisor: u32) -> u64 {
    let mut remainder: u32 = 0;
    div_u64_rem(dividend, divisor, &mut remainder as *mut u32)
}

}
/* kernel/time/time.c::jiffies_to_clock_t */
mod f3 {
#[inline(always)]
unsafe fn div_u64_rem(dividend: u64, divisor: u32, remainder: *mut u32) -> u64 {
    *remainder = (dividend % (divisor as u64)) as u32;
    dividend / (divisor as u64)
}

#[inline(always)]
unsafe fn div_u64(dividend: u64, divisor: u32) -> u64 {
    let mut remainder: u32 = 0;
    div_u64_rem(dividend, divisor, &mut remainder as *mut u32)
}

#[no_mangle]
pub unsafe extern "C" fn jiffies_to_clock_t(x: u64) -> i64 {
    let tick_nsec: u64 = ((1000000000i64 + 250 / 2) / 250) as u64;
    div_u64(x.wrapping_mul(tick_nsec), (1000000000i64 / 100) as u32) as i64
}

}
/* kernel/time/time.c::jiffies_64_to_clock_t */
mod f4 {
#[no_mangle]
pub unsafe extern "C" fn jiffies_64_to_clock_t(x: u64) -> u64 {
    let x = div_u64(x.wrapping_mul(((1000000000i64 + 250 / 2) / 250) as u64), (1000000000i64 / 100) as u32);
    x
}

#[inline]
fn div_u64_rem(dividend: u64, divisor: u32, remainder: *mut u32) -> u64 {
    unsafe {
        *remainder = (dividend % (divisor as u64)) as u32;
    }
    dividend / (divisor as u64)
}

#[inline]
fn div_u64(dividend: u64, divisor: u32) -> u64 {
    let mut remainder: u32 = 0;
    div_u64_rem(dividend, divisor, &mut remainder as *mut u32)
}

}
/* kernel/time/time.c::mktime64 */
mod f5 {
#[no_mangle]
pub unsafe extern "C" fn mktime64(year0: u32, mon0: u32, day: u32, hour: u32, min: u32, sec: u32) -> i64 {
    let mut mon: u32 = mon0;
    let mut year: u32 = year0;

    mon = mon.wrapping_sub(2);
    if 0i32 >= (mon as i32) {
        mon = mon.wrapping_add(12);
        year = year.wrapping_sub(1);
    }

    let a: u32 = (year / 4)
        .wrapping_sub(year / 100)
        .wrapping_add(year / 400)
        .wrapping_add(367u32.wrapping_mul(mon) / 12)
        .wrapping_add(day);
    let mut t: i64 = a as i64;
    t = t
        .wrapping_add(year.wrapping_mul(365) as i64)
        .wrapping_sub(719499);
    t = t.wrapping_mul(24).wrapping_add(hour as i64);
    t = t.wrapping_mul(60).wrapping_add(min as i64);
    t = t.wrapping_mul(60).wrapping_add(sec as i64);
    t
}

}
/* kernel/time/time.c::__msecs_to_jiffies */
mod f6 {
#[no_mangle]
pub unsafe extern "C" fn __msecs_to_jiffies(m: u32) -> u64 {
    if (m as i32) < 0 {
        return (((!0u64) >> 1) as i64 >> 1).wrapping_sub(1) as u64;
    }
    _msecs_to_jiffies(m)
}

#[inline(always)]
fn _msecs_to_jiffies(m: u32) -> u64 {
    let v: i64 = (m as i64).wrapping_add(250i64.wrapping_sub(250) + 4 - 1);
    (v / 4) as u64
}

}
/* lib/math/int_sqrt.c::int_sqrt */
mod f7 {
#[inline(always)]
fn __fls(word: u64) -> u64 {
    63u64 - (word.leading_zeros() as u64)
}

#[no_mangle]
pub unsafe extern "C" fn int_sqrt(x: u64) -> u64 {
    let mut x = x;
    let mut y: u64 = 0;

    if x <= 1 {
        return x;
    }

    let mut m: u64 = 1u64 << (__fls(x) & !1u64);
    while m != 0 {
        let b = y.wrapping_add(m);
        y >>= 1;

        if x >= b {
            x = x.wrapping_sub(b);
            y = y.wrapping_add(m);
        }
        m >>= 2;
    }

    y
}

}
/* kernel/time/time.c::nsecs_to_jiffies64 */
mod f8 {
#[inline(always)]
unsafe fn div_u64_rem(dividend: u64, divisor: u32, remainder: *mut u32) -> u64 {
    *remainder = (dividend % (divisor as u64)) as u32;
    dividend / (divisor as u64)
}

#[inline(always)]
unsafe fn div_u64(dividend: u64, divisor: u32) -> u64 {
    let mut remainder: u32 = 0;
    div_u64_rem(dividend, divisor, &mut remainder as *mut u32)
}

#[no_mangle]
pub unsafe extern "C" fn nsecs_to_jiffies64(n: u64) -> u64 {
    div_u64(n, (1000000000i64 / 250i64) as u32)
}

}
/* kernel/time/time.c::nsec_to_clock_t */
mod f9 {
#[inline(always)]
unsafe fn div_u64_rem(dividend: u64, divisor: u32, remainder: *mut u32) -> u64 {
    *remainder = (dividend % (divisor as u64)) as u32;
    dividend / (divisor as u64)
}

#[inline(always)]
unsafe fn div_u64(dividend: u64, divisor: u32) -> u64 {
    let mut remainder: u32 = 0;
    div_u64_rem(dividend, divisor, &mut remainder as *mut u32)
}

#[no_mangle]
pub unsafe extern "C" fn nsec_to_clock_t(x: u64) -> u64 {
    div_u64(x, (1000000000i64 / 100i64) as u32)
}

}
/* kernel/sched/loadavg.c::calc_load_n */
mod f10 {
const FSHIFT: u32 = 11;
const FIXED_1: u64 = 1u64 << 11;

#[inline]
fn calc_load(load: u64, exp: u64, active: u64) -> u64 {
    let mut newload: u64 = load
        .wrapping_mul(exp)
        .wrapping_add(active.wrapping_mul(FIXED_1.wrapping_sub(exp)));
    if active >= load {
        newload = newload.wrapping_add(FIXED_1 - 1);
    }
    newload / FIXED_1
}

fn fixed_power_int(mut x: u64, frac_bits: u32, mut n: u32) -> u64 {
    let mut result: u64 = 1u64 << frac_bits;
    if n != 0 {
        loop {
            if n & 1 != 0 {
                result = result.wrapping_mul(x);
                result = result.wrapping_add(1u64 << (frac_bits - 1));
                result >>= frac_bits;
            }
            n >>= 1;
            if n == 0 {
                break;
            }
            x = x.wrapping_mul(x);
            x = x.wrapping_add(1u64 << (frac_bits - 1));
            x >>= frac_bits;
        }
    }
    result
}

#[no_mangle]
pub unsafe extern "C" fn calc_load_n(load: u64, exp: u64, active: u64, n: u32) -> u64 {
    calc_load(load, fixed_power_int(exp, FSHIFT, n), active)
}

}
/* lib/math/int_pow.c::int_pow */
mod f11 {
#[no_mangle]
pub unsafe extern "C" fn int_pow(base: u64, exp: u32) -> u64 {
    let mut base = base;
    let mut exp = exp;
    let mut result: u64 = 1;

    while exp != 0 {
        if exp & 1 != 0 {
            result = result.wrapping_mul(base);
        }
        exp >>= 1;
        base = base.wrapping_mul(base);
    }

    result
}

}
/* kernel/sched/core.c::to_ratio */
mod f12 {
#[inline]
unsafe fn div64_u64(dividend: u64, divisor: u64) -> u64 {
    dividend / divisor
}

#[no_mangle]
pub unsafe extern "C" fn to_ratio(period: u64, runtime: u64) -> u64 {
    if runtime == !0u64 {
        return 1u64 << 20;
    }

    if period == 0 {
        return 0;
    }

    div64_u64(runtime.wrapping_shl(20), period)
}

}
/* kernel/time/time.c::__usecs_to_jiffies */
mod f13 {
#[inline(always)]
fn jiffies_to_usecs(j: u64) -> u32 {
    (4000u64.wrapping_mul(j)) as u32
}

#[inline(always)]
fn _usecs_to_jiffies(u: u32) -> u64 {
    ((u as u64) + 4000 - 1) / 4000
}

#[no_mangle]
pub unsafe extern "C" fn __usecs_to_jiffies(u: u32) -> u64 {
    let max: u64 = ((i64::MAX as u64) >> 1) - 1;
    if u > jiffies_to_usecs(max) {
        return max;
    }
    _usecs_to_jiffies(u)
}

}
/* kernel/time/hrtimer.c::ktime_add_safe */
mod f14 {
const KTIME_MAX: i64 = i64::MAX;
const KTIME_SEC_MAX: i64 = i64::MAX / 1000000000i64;

#[inline]
fn ktime_set(secs: i64, nsecs: u64) -> i64 {
    if secs >= KTIME_SEC_MAX {
        return KTIME_MAX;
    }
    secs.wrapping_mul(1000000000i64).wrapping_add(nsecs as i64)
}

#[no_mangle]
pub unsafe extern "C" fn ktime_add_safe(lhs: i64, rhs: i64) -> i64 {
    let mut res: i64 = (lhs as u64).wrapping_add(rhs as u64) as i64;

    if res < 0 || res < lhs || res < rhs {
        res = ktime_set(KTIME_SEC_MAX, 0);
    }

    res
}

}
/* lib/zstd/decompress/zstd_ddict.c::ZSTD_estimateDDictSize */
mod f15 {
#[no_mangle]
pub unsafe extern "C" fn ZSTD_estimateDDictSize(dictSize: u64, dictLoadMethod: u32) -> u64 {
    let base: u64 = 27352;
    base.wrapping_add(if dictLoadMethod == 1 { 0 } else { dictSize })
}

}
/* lib/zstd/decompress/zstd_decompress.c::ZSTD_decodingBufferSize_min */
mod f16 {
#[no_mangle]
pub unsafe extern "C" fn ZSTD_decodingBufferSize_min(windowSize: u64, frameContentSize: u64) -> u64 {
    ZSTD_decodingBufferSize_internal(windowSize, frameContentSize, 1u64 << 17)
}

unsafe fn ZSTD_decodingBufferSize_internal(
    windowSize: u64,
    frameContentSize: u64,
    blockSizeMax: u64,
) -> u64 {
    let ws_min: u64 = if windowSize < (1u64 << 17) { windowSize } else { 1u64 << 17 };
    let blockSize: u64 = if ws_min < blockSizeMax { ws_min } else { blockSizeMax };
    let needed_rb_size: u64 = windowSize
        .wrapping_add(blockSize.wrapping_mul(2))
        .wrapping_add(32 * 2);
    let needed_size: u64 = if frameContentSize < needed_rb_size {
        frameContentSize
    } else {
        needed_rb_size
    };
    let min_rb_size: u64 = needed_size;
    if min_rb_size != needed_size {
        return (16u64).wrapping_neg();
    }
    min_rb_size
}

}
/* arch/x86/lib/inat.c::inat_get_group_attribute */
mod f17 {
const G: u32 = 1 << 12;
const A: u32 = 1 << 15;
const B: u32 = 1 << 16;
const C: u32 = 1 << 19;
const D: u32 = 1 << 20;
const E: u32 = 1 << 21;
const F: u32 = 1 << 22;

fn inat_group_id(attr: u32) -> i32 {
    ((attr & (((1u32 << 5) - 1) << 7)) >> 7) as i32
}

fn inat_group_common_attribute(attr: u32) -> i32 {
    (attr & !(((1u32 << 5) - 1) << 7)) as i32
}

fn inat_has_variant(attr: u32) -> i32 {
    (attr & (1u32 << 19)) as i32
}

fn group_table(n: i32, l: i32) -> Option<[u32; 8]> {
    let t: [u32; 8] = match (n, l) {
        (4, 0) => [G | A, 0, 0, 0, 0, 0, 0, G],
        (5, 0) => [(6 * G) | A, 0, 0, 0, 0, 0, 0, 6 * G],
        (6, 0) => [G | A, G | A, A, A, A, A, A, A],
        (7, 0) => [(6 * G) | A, (6 * G) | A, A, A, A, A, A, A],
        (8, 0) => [A, A, 0, 0, 0, 0, 0, 0],
        (9, 0) => [A, A, A | B, A, A | B, A, A | B, 0],
        (10, 0) => [A, A, A, A, A, A, C, 0],
        (10, 3) => [0, 0, 0, 0, 0, 0, A, 0],
        (11, 0) => [A, A, A, A, A, C, A, A],
        (11, 2) => [0, 0, 0, 0, 0, A, 0, 0],
        (13, 0) => [A, A, A, A, 0, 0, 0, 0],
        (14, 0) => [A, 0, 0, 0, 0, 0, 0, 0],
        (15, 0) => [0, C, 0, 0, 0, 0, 0, 0],
        (15, 2) => [0, A, 0, 0, 0, 0, 0, 0],
        (16, 0) => [0, 0, G | A | C, 0, G | A | C, 0, G | A | C, 0],
        (16, 1) => [0, 0, G | A | D, 0, G | A | D, 0, G | A | D, 0],
        (17, 0) => [C, C, G | A | C, 0, G | A | C, 0, G | A | C, 0],
        (17, 1) => [G | A | D | F, G | A | D | F, G | A | D, 0, G | A | D, 0, G | A | D, 0],
        (18, 0) => [0, 0, G | A | C, C, 0, 0, G | A | C, C],
        (18, 1) => [0, 0, G | A | D, G | A | D, 0, 0, G | A | D, G | A | D],
        (21, 0) => [C, C, A | D | C, A | D | C, C, C, C, 0],
        (21, 1) => [0, 0, 0, 0, 0, 0, A, 0],
        (21, 2) => [A, A, A, A, A, A, A, 0],
        (21, 3) => [0, 0, 0, 0, 0, 0, A, 0],
        (24, 0) => [0, A, 0, 0, 0, 0, A | C, A | C],
        (24, 1) => [0, 0, 0, 0, 0, 0, A, 0],
        (24, 2) => [0, 0, 0, 0, 0, 0, A, A],
        (25, 0) => [0, C, C, 0, 0, C, C, 0],
        (25, 1) => [0, A | D | F, A | D | F, 0, 0, A | D | F, A | D | F, 0],
        (26, 0) => [0, C, C, 0, 0, C, C, 0],
        (26, 1) => [0, A | D | F, A | D | F, 0, 0, A | D | F, A | D | F, 0],
        (27, 0) => [0, A | D | E, A | D | E, A | D | E, 0, 0, 0, 0],
        (28, 0) => [0, A | D, A | D, A | D, A | D, A | D, A | D, A | D],
        (29, 0) => [0, A | D, 0, 0, 0, 0, A | D, 0],
        (30, 0) => [A | D, A | D, 0, 0, 0, 0, 0, 0],
        (31, 0) => [(3 * G) | A | D, (3 * G) | A | D, 0, 0, 0, 0, 0, 0],
        _ => return None,
    };
    Some(t)
}

#[no_mangle]
pub unsafe extern "C" fn inat_get_group_attribute(modrm: u8, lpfx_id: i32, grp_attr: u32) -> u32 {
    let n = inat_group_id(grp_attr);
    let reg = ((modrm & 0x38) >> 3) as usize;

    let mut table = match group_table(n, 0) {
        Some(t) => t,
        None => return inat_group_common_attribute(grp_attr) as u32,
    };
    if inat_has_variant(table[reg & 7]) != 0 && lpfx_id != 0 {
        // Mirror the flat layout of the C two-dimensional array.
        let flat = (n as i64) * 4 + lpfx_id as i64;
        let entry = if flat >= 0 && flat < 128 {
            group_table((flat / 4) as i32, (flat % 4) as i32)
        } else {
            None
        };
        table = match entry {
            Some(t) => t,
            None => return inat_group_common_attribute(grp_attr) as u32,
        };
    }
    table[reg & 7] | inat_group_common_attribute(grp_attr) as u32
}

}
/* lib/bcd.c::_bin2bcd */
mod f18 {
#[no_mangle]
pub unsafe extern "C" fn _bin2bcd(val: u32) -> u8 {
    let t: u32 = val.wrapping_mul(103) >> 10;
    ((t << 4) | val.wrapping_sub(t.wrapping_mul(10))) as u8
}

}
/* lib/bcd.c::_bcd2bin */
mod f19 {
#[no_mangle]
pub unsafe extern "C" fn _bcd2bin(val: u8) -> u32 {
    ((val & 0x0f) as u32).wrapping_add(((val >> 4) as u32).wrapping_mul(10))
}

}
/* arch/x86/kernel/hw_breakpoint.c::encode_dr7 */
mod f20 {
#[inline]
fn __encode_dr7(drnum: i32, len: u32, type_: u32) -> u64 {
    let mut bp_info: u64 = ((len | type_) & 0xf) as u64;
    bp_info = bp_info.wrapping_shl(16i32.wrapping_add(drnum.wrapping_mul(4)) as u32);
    bp_info |= (0x2i32.wrapping_shl(drnum.wrapping_mul(2) as u32)) as i64 as u64;
    bp_info
}

#[no_mangle]
pub unsafe extern "C" fn encode_dr7(drnum: i32, len: u32, type_: u32) -> u64 {
    __encode_dr7(drnum, len, type_) | 0x200
}

}
/* arch/x86/lib/cpu.c::x86_family */
mod f21 {
fn __x86_family(base_fam: u32, ext_fam: u32) -> u32 {
    let mut base_fam = base_fam;
    if base_fam == 0xf {
        base_fam = base_fam.wrapping_add(ext_fam);
    }
    base_fam
}

#[no_mangle]
pub unsafe extern "C" fn x86_family(sig: u32) -> u32 {
    __x86_family((sig >> 8) & 0xf, (sig >> 20) & 0xff)
}

}
/* arch/x86/kernel/apic/apic_common.c::apic_flat_calc_apicid */
mod f22 {
#[no_mangle]
pub unsafe extern "C" fn apic_flat_calc_apicid(cpu: u32) -> u32 {
    1u32.wrapping_shl(cpu)
}

}
/* fs/pipe.c::round_pipe_size */
mod f23 {
#[inline(always)]
fn fls(x: u32) -> i32 {
    if x == 0 {
        0
    } else {
        32 - x.leading_zeros() as i32
    }
}

#[inline(always)]
fn fls64(x: u64) -> i32 {
    if x == 0 {
        0
    } else {
        64 - x.leading_zeros() as i32
    }
}

#[inline(always)]
fn fls_long(l: u64) -> u32 {
    fls64(l) as u32
}

#[inline(always)]
fn __ilog2_u32(n: u32) -> i32 {
    fls(n).wrapping_sub(1)
}

#[inline(always)]
fn __ilog2_u64(n: u64) -> i32 {
    fls64(n).wrapping_sub(1)
}

#[inline(always)]
fn __roundup_pow_of_two(n: u64) -> u64 {
    1u64.wrapping_shl(fls_long(n.wrapping_sub(1)))
}

#[no_mangle]
pub unsafe extern "C" fn round_pipe_size(size: u32) -> u32 {
    if size > (1u32 << 31) {
        return 0;
    }
    if (size as u64) < (1u64 << 12) {
        return (1u64 << 12) as u32;
    }
    __roundup_pow_of_two(size as u64) as u32
}

}
/* lib/hexdump.c::hex_to_bin */
mod f24 {
#[no_mangle]
pub unsafe extern "C" fn hex_to_bin(ch: u8) -> i32 {
    let c = ch as i32;
    let cu = (ch & 0xdf) as i32;
    let a1 = c.wrapping_sub(0x30).wrapping_add(1) as u32;
    let a2 = ((c.wrapping_sub(0x39).wrapping_sub(1)) & (0x30i32 - 1).wrapping_sub(c)) as u32 >> 8;
    let b1 = cu.wrapping_sub(0x41).wrapping_add(11) as u32;
    let b2 = ((cu.wrapping_sub(0x46).wrapping_sub(1)) & (0x41i32 - 1).wrapping_sub(cu)) as u32 >> 8;
    (0xffff_ffffu32
        .wrapping_add(a1 & a2)
        .wrapping_add(b1 & b2)) as i32
}

}
/* arch/x86/lib/cpu.c::x86_stepping */
mod f25 {
#[no_mangle]
pub unsafe extern "C" fn x86_stepping(sig: u32) -> u32 {
    sig & 0xf
}

}
/* arch/x86/events/utils.c::common_branch_type */
mod f26 {
#[inline(always)]
fn variable__ffs(word: u64) -> u64 {
    word.trailing_zeros() as u64
}

static BRANCH_MAP: [i32; 16] = [
    4,  // CALL
    6,  // RET
    7,  // SYSCALL
    8,  // SYSRET
    0,  // UNKNOWN
    11, // ERET
    1,  // COND
    2,  // UNCOND
    12, // IRQ
    5,  // IND_CALL
    0,  // UNKNOWN
    0,  // UNKNOWN
    14, // NO_TX
    4,  // CALL
    0,  // UNKNOWN
    3,  // IND
];

#[no_mangle]
pub unsafe extern "C" fn common_branch_type(type_: i32) -> i32 {
    let t = type_ >> 2;

    if t != 0 {
        let i = variable__ffs(t as u64) as i32;
        if i < 16 {
            return BRANCH_MAP[i as usize];
        }
    }

    0
}

}
/* arch/x86/lib/misc.c::num_digits */
mod f27 {
#[no_mangle]
pub unsafe extern "C" fn num_digits(val: i32) -> i32 {
    let mut val = val;
    let mut m: i64 = 10;
    let mut d: i32 = 1;

    if val < 0 {
        d = d.wrapping_add(1);
        val = val.wrapping_neg();
    }

    while (val as i64) >= m {
        m = m.wrapping_mul(10);
        d = d.wrapping_add(1);
    }
    d
}

}
/* lib/kfifo.c::__kfifo_max_r */
mod f28 {
#[no_mangle]
pub unsafe extern "C" fn __kfifo_max_r(len: u32, recsize: u64) -> u32 {
    let max: u32 = 1i32
        .wrapping_shl(recsize.wrapping_shl(3) as u32)
        .wrapping_sub(1) as u32;

    if len > max {
        return max;
    }
    len
}

}
/* arch/x86/kernel/fpu/xstate.c::xfeature_size */
mod f29 {
use core::arch::x86_64::__cpuid_count;

unsafe fn native_cpuid(eax: *mut u32, ebx: *mut u32, ecx: *mut u32, edx: *mut u32) {
    let r = __cpuid_count(*eax, *ecx);
    *eax = r.eax;
    *ebx = r.ebx;
    *ecx = r.ecx;
    *edx = r.edx;
}

unsafe fn cpuid_count(op: u32, count: i32, eax: *mut u32, ebx: *mut u32, ecx: *mut u32, edx: *mut u32) {
    *eax = op;
    *ecx = count as u32;
    native_cpuid(eax, ebx, ecx, edx);
}

#[no_mangle]
pub unsafe extern "C" fn xfeature_size(xfeature_nr: i32) -> i32 {
    let mut eax: u32 = 0;
    let mut ebx: u32 = 0;
    let mut ecx: u32 = 0;
    let mut edx: u32 = 0;

    // CHECK_XFEATURE: warnings only, no code produced
    cpuid_count(0x0d, xfeature_nr, &mut eax, &mut ebx, &mut ecx, &mut edx);
    eax as i32
}

}
/* arch/x86/lib/inat.c::inat_get_xop_attribute */
mod f30 {
#[no_mangle]
pub unsafe extern "C" fn inat_get_xop_attribute(opcode: u8, map_select: u8) -> u32 {
    if map_select < 0x08 || map_select > 0x1f {
        return 0;
    }
    let map = map_select - 0x08;

    const F: u32 = (1u32 << 15) | (1u32 << 20);
    const IMM1: u32 = (1u32 << 12) | F;

    match map {
        0 => match opcode {
            0x85..=0x87
            | 0x8e..=0x8f
            | 0x95..=0x97
            | 0x9e..=0x9f
            | 0xa2..=0xa3
            | 0xa6
            | 0xb6
            | 0xc0..=0xc3
            | 0xcc..=0xcf
            | 0xec..=0xef => IMM1,
            _ => 0,
        },
        1 => match opcode {
            0x01 => (28u32 << 7) | F,
            0x02 => (29u32 << 7) | F,
            0x12 => (30u32 << 7) | F,
            0x80..=0x83
            | 0x90..=0x9b
            | 0xc1..=0xc3
            | 0xc6..=0xc7
            | 0xcb
            | 0xd1..=0xd3
            | 0xd6..=0xd7
            | 0xdb
            | 0xe1..=0xe3 => F,
            _ => 0,
        },
        2 => match opcode {
            0x10 => (3u32 << 12) | F,
            0x12 => (31u32 << 7) | F,
            _ => 0,
        },
        _ => 0,
    }
}

}
/* fs/fs_dirent.c::fs_ftype_to_dtype */
mod f31 {
#[no_mangle]
pub unsafe extern "C" fn fs_ftype_to_dtype(filetype: u32) -> u8 {
    const FS_DTYPE_BY_FTYPE: [u8; 8] = [0, 8, 4, 2, 6, 1, 12, 10];

    if filetype >= 8 {
        return 0;
    }

    match FS_DTYPE_BY_FTYPE.get(filetype as usize) {
        Some(&v) => v,
        None => 0,
    }
}

}
/* fs/fs_dirent.c::fs_umode_to_ftype */
mod f32 {
#[no_mangle]
pub unsafe extern "C" fn fs_umode_to_ftype(mode: u16) -> u8 {
    static FS_FTYPE_BY_DTYPE: [u8; 16] = [0, 5, 3, 0, 2, 0, 4, 0, 1, 0, 7, 0, 6, 0, 0, 0];
    let idx = (((mode as i32) & 0o170000) >> 12) as usize;
    FS_FTYPE_BY_DTYPE[idx]
}

}
/* drivers/tty/tty_ioctl.c::tty_get_char_size */
mod f33 {
#[no_mangle]
pub unsafe extern "C" fn tty_get_char_size(cflag: u32) -> u8 {
    match cflag & 0x00000030 {
        0x00000000 => 5,
        0x00000010 => 6,
        0x00000020 => 7,
        _ => 8,
    }
}

}
/* arch/x86/kernel/perf_regs.c::perf_reg_validate */
mod f34 {
#[no_mangle]
pub unsafe extern "C" fn perf_reg_validate(mask: u64) -> i32 {
    let nosupport: u64 = (1u64 << 12) | (1u64 << 13) | (1u64 << 14) | (1u64 << 15);
    let reserved: u64 = ((1u64 << 32) - 1) & !((1u64 << 24) - 1);
    if mask == 0 || (mask & (nosupport | reserved)) != 0 {
        return -22;
    }
    0
}

}
/* mm/memblock.c::memblock_addrs_overlap */
mod f35 {
#[no_mangle]
pub unsafe extern "C" fn memblock_addrs_overlap(base1: u64, size1: u64, base2: u64, size2: u64) -> u64 {
    ((base1 < base2.wrapping_add(size2)) && (base2 < base1.wrapping_add(size1))) as u64
}

}
/* drivers/tty/serial/serial_core.c::uart_iotype_mmio */
mod f36 {
#[no_mangle]
pub unsafe extern "C" fn uart_iotype_mmio(iotype: i32) -> bool {
    match iotype {
        2 | 3 | 4 | 5 | 6 | 7 => true,
        _ => false,
    }
}

}
/* drivers/base/core.c::device_link_flag_is_sync_state_only */
mod f37 {
#[no_mangle]
pub unsafe extern "C" fn device_link_flag_is_sync_state_only(flags: u32) -> bool {
    let mask: u64 = (1u64 << 8) | (1u64 << 9) | (1u64 << 6);
    ((flags as u64) & !mask) == (1u64 << 7)
}

}
/* arch/x86/mm/fault.c::fault_in_kernel_space */
mod f38 {
#[inline(always)]
fn task_size_max() -> u64 {
    (1u64 << 47).wrapping_sub(1u64 << 12)
}

#[inline(always)]
fn is_vsyscall_vaddr(vaddr: u64) -> bool {
    (vaddr & !((1u64 << 12) - 1)) == 10u64.wrapping_mul(1u64 << 20).wrapping_neg()
}

#[no_mangle]
pub unsafe extern "C" fn fault_in_kernel_space(address: u64) -> bool {
    if is_vsyscall_vaddr(address) {
        return false;
    }
    address >= task_size_max()
}

}
/* drivers/tty/serial/serial_core.c::uart_iotype_io */
mod f39 {
#[no_mangle]
pub unsafe extern "C" fn uart_iotype_io(iotype: i32) -> bool {
    match iotype {
        0 | 1 => true,
        _ => false,
    }
}

}
/* lib/zstd/common/entropy_common.c::FSE_isError */
mod f40 {
#[inline]
fn ERR_isError(code: u64) -> u32 {
    (code > (120u64).wrapping_neg()) as u32
}

#[no_mangle]
pub unsafe extern "C" fn FSE_isError(code: u64) -> u32 {
    ERR_isError(code)
}

}
/* lib/zstd/common/entropy_common.c::HUF_isError */
mod f41 {
#[no_mangle]
pub unsafe extern "C" fn HUF_isError(code: u64) -> u32 {
    ERR_isError(code)
}

fn ERR_isError(code: u64) -> u32 {
    (code > (120u64).wrapping_neg()) as u32
}

}
/* lib/zstd/common/zstd_common.c::ZSTD_isError */
mod f42 {
const ZSTD_ERROR_MAX_CODE: u64 = 120;

#[inline]
fn err_is_error(code: u64) -> u32 {
    (code > 0u64.wrapping_sub(ZSTD_ERROR_MAX_CODE)) as u32
}

#[no_mangle]
pub unsafe extern "C" fn ZSTD_isError(code: u64) -> u32 {
    err_is_error(code)
}

}
/* lib/zstd/common/zstd_common.c::ZSTD_getErrorCode */
mod f43 {
const ZSTD_ERROR_MAX_CODE: u64 = 120;

#[inline]
fn err_is_error(code: u64) -> u32 {
    (code > (ZSTD_ERROR_MAX_CODE.wrapping_neg())) as u32
}

#[inline]
fn err_get_error_code(code: u64) -> u32 {
    if err_is_error(code) == 0 {
        return 0;
    }
    (0u64.wrapping_sub(code)) as u32
}

#[no_mangle]
pub unsafe extern "C" fn ZSTD_getErrorCode(code: u64) -> u32 {
    err_get_error_code(code)
}

}
