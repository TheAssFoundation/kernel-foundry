extern "C" {
    fn ZSTD_getErrorCode(function_result: u64) -> u32;
}

#[no_mangle]
pub unsafe extern "C" fn zstd_get_error_code(code: u64) -> u32 {
    ZSTD_getErrorCode(code)
}
