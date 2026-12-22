#[no_mangle]
pub unsafe extern "C" fn strchrnul(s: *const u8, c: i32) -> *mut u8 {
    let ch = c as u8;
    let mut p = s;
    while *p != 0 && *p != ch {
        p = p.add(1);
    }
    p as *mut u8
}
