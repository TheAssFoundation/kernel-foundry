#[no_mangle]
pub unsafe extern "C" fn strreplace(str: *mut u8, old: u8, new: u8) -> *mut u8 {
    let mut s = str;
    while *s != 0 {
        if *s == old {
            *s = new;
        }
        s = s.add(1);
    }
    str
}
