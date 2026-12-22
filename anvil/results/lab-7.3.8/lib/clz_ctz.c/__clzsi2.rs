#[inline(always)]
fn fls(x: u32) -> i32 {
    if x == 0 {
        0
    } else {
        32 - x.leading_zeros() as i32
    }
}

#[no_mangle]
pub unsafe extern "C" fn __clzsi2(val: i32) -> i32 {
    32i32.wrapping_sub(fls(val as u32))
}
