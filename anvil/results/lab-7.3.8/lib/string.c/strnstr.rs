extern "C" {
    fn strlen(s: *const u8) -> u64;
    fn memcmp(a: *const u8, b: *const u8, n: u64) -> i32;
}

#[no_mangle]
pub unsafe extern "C" fn strnstr(s1: *const u8, s2: *const u8, len: u64) -> *mut u8 {
    let mut s1 = s1;
    let mut len = len;
    let l2 = strlen(s2);
    if l2 == 0 {
        return s1 as *mut u8;
    }
    while len >= l2 {
        len = len.wrapping_sub(1);
        if memcmp(s1, s2, l2) == 0 {
            return s1 as *mut u8;
        }
        s1 = s1.add(1);
    }
    core::ptr::null_mut()
}
