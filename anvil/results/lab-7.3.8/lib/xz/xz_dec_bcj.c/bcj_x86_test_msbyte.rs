#[no_mangle]
pub unsafe extern "C" fn bcj_x86_test_msbyte(b: u8) -> i32 {
    (b == 0x00 || b == 0xFF) as i32
}
