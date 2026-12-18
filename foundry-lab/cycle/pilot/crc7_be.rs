// SPDX-License-Identifier: GPL-2.0-only
//! Linux left-aligned CRC-7, polynomial x^7 + x^3 + 1.
#![no_std]
#[forbid(unsafe_code)]
#[inline(always)]
fn step(crc: u8, byte: u8) -> u8 {
    let mut v = crc ^ byte;
    for _ in 0..8 {
        v = (v << 1) ^ (0x12 & 0u8.wrapping_sub(v >> 7));
    }
    v
}
/// Update a big-endian CRC, preserving the seed for empty input.
///
/// # Safety
/// The caller keeps the next len bytes valid and readable for this call.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn crc7_be(mut crc: u8, p: *const u8, len: usize) -> u8 {
    for i in 0..len {
        // SAFETY: the ABI caller owns the buffer. No read at length zero.
        crc = step(crc, unsafe { p.add(i).read() });
    }
    crc
}
