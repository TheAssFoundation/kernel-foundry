#[no_mangle]
pub unsafe extern "C" fn end_of_region(c: u8) -> bool {
    let is_space = (c >= 9 && c <= 13) || c == 32 || c == 160;
    let end_region = is_space || c == b',';
    end_region || c == 0 || c == b'\n'
}
