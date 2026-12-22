extern "C" {
    fn kstrtoull(s: *const u8, base: u32, res: *mut u64) -> i32;
}

#[no_mangle]
pub unsafe extern "C" fn kstrtouint(s: *const u8, base: u32, res: *mut u32) -> i32 {
    let mut tmp: u64 = 0;
    let rv = kstrtoull(s, base, &mut tmp as *mut u64);
    if rv < 0 {
        return rv;
    }
    if tmp != (tmp as u32) as u64 {
        return -34;
    }
    *res = tmp as u32;
    0
}
