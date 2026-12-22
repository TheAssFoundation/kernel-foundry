#[inline]
fn is_space_ctype(c: u8) -> bool {
    (c >= 9 && c <= 13) || c == 32 || c == 160
}

#[inline]
fn end_of_str(c: u8) -> bool {
    c == 0 || c == b'\n'
}

#[inline]
fn __end_of_region(c: u8) -> bool {
    is_space_ctype(c) || c == b','
}

#[no_mangle]
pub unsafe extern "C" fn bitmap_find_region(str: *const u8) -> *mut u8 {
    let mut s = str;
    while __end_of_region(*s) {
        s = s.add(1);
    }
    if end_of_str(*s) {
        core::ptr::null_mut()
    } else {
        s as *mut u8
    }
}
