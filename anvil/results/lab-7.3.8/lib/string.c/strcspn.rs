extern "C" {
    fn strchr(s: *const u8, c: i32) -> *const u8;
}

#[no_mangle]
pub unsafe extern "C" fn strcspn(s: *const u8, reject: *const u8) -> u64 {
    let mut p = s;
    while *p != 0 {
        if !strchr(reject, *p as i32).is_null() {
            break;
        }
        p = p.add(1);
    }
    (p as usize).wrapping_sub(s as usize) as u64
}
