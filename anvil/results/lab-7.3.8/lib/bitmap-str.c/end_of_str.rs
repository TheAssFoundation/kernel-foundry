#[no_mangle]
pub unsafe extern "C" fn end_of_str(c: u8) -> bool {
    c == 0 || c == b'\n'
}
