// SPDX-License-Identifier: GPL-2.0-only
//! Linux CRC-16. The public ABI accepts a null pointer only at length zero.
#![no_std]
#[forbid(unsafe_code)]
#[inline(always)]
fn step(crc: u16, byte: u8) -> u16 {
    let mut v = crc ^ byte as u16;
    for _ in 0..8 {
        v = (v >> 1) ^ (0xa001 & 0u16.wrapping_sub(v & 1));
    }
    v
}
/// Update a little-endian CRC, preserving the seed for empty input.
///
/// # Safety
/// The caller keeps the next len bytes valid and readable for this call.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn crc16(mut crc: u16, p: *const u8, len: usize) -> u16 {
    for i in 0..len {
        // SAFETY: i is in range by construction. No slice or aliasing promise.
        crc = step(crc, unsafe { p.add(i).read() });
    }
    crc
}
