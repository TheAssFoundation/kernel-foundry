extern "C" {
    fn strlen(s: *const u8) -> usize;
    fn memcmp(a: *const u8, b: *const u8, n: usize) -> i32;
}

#[no_mangle]
pub unsafe extern "C" fn strstr(s1: *const u8, s2: *const u8) -> *mut u8 {
    let mut s1 = s1;
    let l2 = strlen(s2);
    if l2 == 0 {
        return s1 as *mut u8;
    }
    let mut l1 = strlen(s1);
    while l1 >= l2 {
        l1 = l1.wrapping_sub(1);
        if memcmp(s1, s2, l2) == 0 {
            return s1 as *mut u8;
        }
        s1 = s1.add(1);
    }
    core::ptr::null_mut()
}
