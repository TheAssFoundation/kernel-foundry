const ZSTD_ERROR_MAX_CODE: u64 = 120;

#[inline]
fn err_is_error(code: u64) -> u32 {
    (code > (ZSTD_ERROR_MAX_CODE.wrapping_neg())) as u32
}

#[inline]
fn err_get_error_code(code: u64) -> u32 {
    if err_is_error(code) == 0 {
        return 0;
    }
    (0u64.wrapping_sub(code)) as u32
}

#[no_mangle]
pub unsafe extern "C" fn ZSTD_getErrorCode(code: u64) -> u32 {
    err_get_error_code(code)
}
