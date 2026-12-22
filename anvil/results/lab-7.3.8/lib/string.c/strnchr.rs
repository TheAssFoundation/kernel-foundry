#[no_mangle]
pub unsafe extern "C" fn strnchr(s: *const u8, count: u64, c: i32) -> *mut u8 {
    let mut s = s;
    let mut count = count;
    let ch = c as u8;
    while count != 0 {
        count -= 1;
        let v = *s;
        if v == ch {
            return s as *mut u8;
        }
        s = s.add(1);
        if v == 0 {
            break;
        }
    }
    core::ptr::null_mut()
}
