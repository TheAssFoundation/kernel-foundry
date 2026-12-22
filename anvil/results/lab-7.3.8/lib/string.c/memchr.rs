#[no_mangle]
pub unsafe extern "C" fn memchr(s: *const u8, c: i32, n: u64) -> *mut u8 {
    let mut p = s;
    let mut n = n;
    let ch = c as u8;
    while n != 0 {
        n = n.wrapping_sub(1);
        let cur = *p;
        p = p.add(1);
        if ch == cur {
            return p.sub(1) as *mut u8;
        }
    }
    core::ptr::null_mut()
}
