extern "C" {
    fn kstrtoll(s: *const u8, base: u32, res: *mut i64) -> i32;
}

#[no_mangle]
pub unsafe extern "C" fn kstrtoint(s: *const u8, base: u32, res: *mut u32) -> i32 {
    let mut tmp: i64 = 0;
    let rv = kstrtoll(s, base, &mut tmp as *mut i64);
    if rv < 0 {
        return rv;
    }
    if tmp != (tmp as i32) as i64 {
        return -34;
    }
    *res = tmp as u32;
    0
}
