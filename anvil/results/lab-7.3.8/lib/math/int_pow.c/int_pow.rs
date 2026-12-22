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
