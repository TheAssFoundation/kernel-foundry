#[inline(always)]
fn variable__ffs(word: u64) -> u64 {
    word.trailing_zeros() as u64
}

#[no_mangle]
pub unsafe extern "C" fn __ctzsi2(val: i32) -> i32 {
    variable__ffs(val as i64 as u64) as i32
}
