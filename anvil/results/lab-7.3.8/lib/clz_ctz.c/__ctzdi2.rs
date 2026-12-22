#[inline(always)]
unsafe fn variable__ffs(word: u64) -> u64 {
    word.trailing_zeros() as u64
}

#[inline(always)]
unsafe fn __ffs64(word: u64) -> u32 {
    variable__ffs(word) as u32
}

#[no_mangle]
pub unsafe extern "C" fn __ctzdi2(val: u64) -> i32 {
    __ffs64(val) as i32
}
