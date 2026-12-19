// SPDX-License-Identifier: GPL-2.0-only
//! Kernel Foundry math helpers.
#![no_std]
#[forbid(unsafe_code)]
mod implementation {
    #[inline(always)]
    pub(super) fn int_pow(mut base: u64, mut exp: u32) -> u64 {
        let mut result: u64 = 1 as u64;
        while exp != 0 {
            if exp & 1 as u32 != 0 {
                result = result.wrapping_mul(base);
            }
            exp >>= 1 as i32;
            base = base.wrapping_mul(base);
        }
        return result;
    }
    #[inline(always)]
    pub(super) fn int_sqrt(x: u64) -> u64 {
        // lib/math/int_sqrt.c, starting at the highest possible power of four.
        // Extra leading rounds leave both x and the zero root unchanged.
        let mut rem = x;
        let mut root = 0u64;
        let mut bit = 1u64 << 62;
        for _ in 0..32 {
            let trial = root.wrapping_add(bit);
            root >>= 1;
            if rem >= trial {
                rem = rem.wrapping_sub(trial);
                root = root.wrapping_add(bit);
            }
            bit >>= 2;
        }
        root
    }
    #[inline(always)]
    pub(super) fn num_digits(val: i32) -> i32 {
        if val == i32::MIN { return 2; } // Preserve the historical C width on this arm only.
        let magnitude = val.wrapping_abs().max(1) as u32;
        1 + i32::from(val < 0) + magnitude.ilog10() as i32
    }
}
#[unsafe(export_name = "int_pow")]
/// Kernel C ABI bridge.
pub extern "C" fn kf_export_0(arg0: u64, arg1: u32) -> u64 {
    implementation::int_pow(arg0, arg1)
}
#[unsafe(export_name = "int_sqrt")]
/// Kernel C ABI bridge.
pub extern "C" fn kf_export_1(arg0: u64) -> u64 {
    implementation::int_sqrt(arg0)
}
#[unsafe(export_name = "num_digits")]
/// Kernel C ABI bridge.
pub extern "C" fn kf_export_2(arg0: i32) -> i32 {
    implementation::num_digits(arg0)
}
