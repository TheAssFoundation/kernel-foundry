#[no_mangle]
pub unsafe extern "C" fn strrchr(s: *const u8, c: i32) -> *mut u8 {
    let mut last: *const u8 = core::ptr::null();
    let mut p = s;
    let ch = c as u8;
    loop {
        let v = *p;
        if v == ch {
            last = p;
        }
        p = p.add(1);
        if v == 0 {
            break;
        }
    }
    last as *mut u8
}
