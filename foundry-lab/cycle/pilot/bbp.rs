// SPDX-License-Identifier: GPL-2.0-only
//! Integer BBP diagnostic. C caller supplies an exclusive, aligned, zero-initialized buffer.
#![no_std]
#![deny(warnings)]

// Keep fixed bounds visible to rustc. At opt-level=s, Zip can introduce
// globally visible generic instances in an object with a single ABI entry.
const RADIX: u32 = 1_000_000_000;
type Limbs = [u32; 25];

#[repr(C)]
/// Scratch and result area shared with the C diagnostic.
pub struct Output {
    acc: Limbs,
    power: Limbs,
    term: Limbs,
    terms: u32,
    bound: u32,
    digits: [u8; 218],
}
const _: () = assert!(core::mem::size_of::<Output>() == 528);
const _: () = assert!(core::mem::offset_of!(Output, digits) == 308);

#[inline(always)]
fn fraction(src: &Limbs, dst: &mut Limbs, den: u32) -> bool {
    if den == 0 || den > 2048 { return false; }
    let d = den as u64;
    let mut r = 0_u64;
    for i in (0..src.len()).rev() {
        let (x, y) = (&src[i], &mut dst[i]);
        // At most 2048 * 10^9 - 1. The checked operations have no truncation.
        let Some(v) = r.checked_mul(RADIX as u64).and_then(|n| n.checked_add(*x as u64))
            else { return false; };
        *y = (v / d) as u32;
        r = v % d;
    }
    true
}

#[inline(always)]
fn accumulate(x: &mut Limbs, y: &Limbs, subtract: bool) -> bool {
    let mut carry = 0_u32;
    for i in 0..x.len() {
        let (a, b) = (&mut x[i], &y[i]);
        if *a >= RADIX || *b >= RADIX { return false; }
        // Both limbs are strictly below 10^9. The largest temporary is 2*10^9.
        let v = b.wrapping_add(carry);
        if subtract {
            carry = (*a < v) as u32;
            *a = a.wrapping_add(carry * RADIX).wrapping_sub(v);
        } else {
            let s = a.wrapping_add(v);
            carry = (s >= RADIX) as u32;
            *a = s.wrapping_sub(carry * RADIX);
        }
    }
    carry == 0
}

#[inline(always)]
fn contribution(w: &mut Output, d: u32, count: u8, negative: bool) -> bool {
    if !fraction(&w.power, &mut w.term, d) { return false; }
    for _ in 0..count {
        if !accumulate(&mut w.acc, &w.term, negative) { return false; }
    }
    true
}

// No allocation, global mutable state, recursion, or external calls. The limit is
// supplied at runtime so the host can also test failure on premature termination.
#[no_mangle]
#[link_section = ".init.text"]
/// Compute the BBP probe within the supplied workspace.
pub extern "C" fn kf_bbp(w: &mut Output, cap: u32) -> i32 {
    if cap > 256 || w.terms != 0 || w.bound != 0 { return -1; }
    if w.acc.iter().any(|x| *x != 0) || w.power.iter().any(|x| *x != 0) {return -2;}
    w.power[24] = 1;
    let mut k = 0_u32;
    while w.power.iter().any(|x| *x != 0) {
        if k >= cap { return -3; }
        let d = k << 3;
        if !contribution(w, d | 1, 4, false)
            || !contribution(w, d | 4, 2, true)
            || !contribution(w, d | 5, 1, true)
            || !contribution(w, d | 6, 1, true) {return -4;}
        let mut r = 0_u64;
        for x in w.power.iter_mut().rev() {
            let v = r.wrapping_mul(RADIX as u64).wrapping_add(*x as u64);
            *x = (v >> 4) as u32;
            r = v & 15;
        }
        k = k.wrapping_add(1);
    }
    if w.acc[24] > 9 {return -5;}
    w.digits[0] = b'0'.wrapping_add(w.acc[24] as u8);
    for i in 0..24 {
        let mut v = w.acc[23 - i];
        for j in (0..9).rev() {
            w.digits[1 + 9 * i + j] = b'0'.wrapping_add((v % 10) as u8);
            v /= 10;
        }
    }
    w.digits[217] = 0;
    w.terms = k;
    w.bound = k.wrapping_mul(8).wrapping_add(9);
    0
}
