extern "C" {
    fn strchr(s: *const u8, c: i32) -> *mut u8;
}

#[no_mangle]
pub unsafe extern "C" fn strpbrk(cs: *const u8, ct: *const u8) -> *mut u8 {
    let mut sc = cs;
    while *sc != 0 {
        if !strchr(ct, *sc as i32).is_null() {
            return sc as *mut u8;
        }
        sc = sc.add(1);
    }
    core::ptr::null_mut()
}
