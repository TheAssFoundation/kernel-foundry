#[inline(always)]
fn fls64(x: u64) -> i32 {
    if x == 0 {
        0
    } else {
        64 - x.leading_zeros() as i32
    }
}

#[no_mangle]
pub unsafe extern "C" fn __clzdi2(val: u64) -> i32 {
    64i32.wrapping_sub(fls64(val))
}
