extern "C" {
    fn memcmp(a: *const u8, b: *const u8, n: u64) -> i32;
}

#[no_mangle]
pub unsafe extern "C" fn bcmp(a: *const u8, b: *const u8, len: u64) -> i32 {
    memcmp(a, b, len)
}
