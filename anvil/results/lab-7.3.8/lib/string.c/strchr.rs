#[no_mangle]
pub unsafe extern "C" fn strchr(s: *const u8, c: i32) -> *mut u8 {
    let ch = c as u8;
    let mut p = s;
    while *p != ch {
        if *p == 0 {
            return core::ptr::null_mut();
        }
        p = p.add(1);
    }
    p as *mut u8
}
