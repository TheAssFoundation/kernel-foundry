extern "C" {
    fn kstrtoll(s: *const u8, base: u32, res: *mut i64) -> i32;
}

#[no_mangle]
pub unsafe extern "C" fn kstrtos16(s: *const u8, base: u32, res: *mut u16) -> i32 {
    let mut tmp: i64 = 0;
    let rv = kstrtoll(s, base, &mut tmp as *mut i64);
    if rv < 0 {
        return rv;
    }
    if tmp != (tmp as i16) as i64 {
        return -34;
    }
    *res = tmp as u16;
    0
}
