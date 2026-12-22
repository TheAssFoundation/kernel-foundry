extern "C" {
    fn ZSTD_isError(result: u64) -> u32;
}

#[no_mangle]
pub unsafe extern "C" fn zstd_is_error(code: u64) -> u32 {
    ZSTD_isError(code)
}
