// Generated research candidate. See candidate.json for input identities.
#![no_std]
#[forbid(unsafe_code)]
mod implementation {
    #[inline(always)]
    pub fn int_pow(mut base: u64, mut exp: u32) -> u64 {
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
    pub fn int_sqrt(x: u64) -> u64 {
        x.isqrt()
    }
    #[inline(always)]
    pub fn num_digits(val: i32) -> i32 {
        let magnitude = val.wrapping_abs().max(1) as u32;
        1 + i32::from(val < 0) + magnitude.ilog10() as i32
    }
}
#[unsafe(export_name = "int_pow")]
pub extern "C" fn kf_export_0(arg0: u64, arg1: u32) -> u64 {
    implementation::int_pow(arg0, arg1)
}
#[unsafe(export_name = "int_sqrt")]
pub extern "C" fn kf_export_1(arg0: u64) -> u64 {
    implementation::int_sqrt(arg0)
}
#[unsafe(export_name = "num_digits")]
pub extern "C" fn kf_export_2(arg0: i32) -> i32 {
    implementation::num_digits(arg0)
}
