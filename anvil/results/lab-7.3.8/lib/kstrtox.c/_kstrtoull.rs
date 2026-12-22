extern "C" {
    fn _parse_integer_fixup_radix(s: *const u8, base: *mut u32) -> *const u8;
    fn _parse_integer_limit(
        s: *const u8,
        base: u32,
        p: *mut u64,
        max_chars: usize,
        init: u64,
    ) -> u32;
}

#[no_mangle]
pub unsafe extern "C" fn _kstrtoull(s: *const u8, base: u32, res: *mut u64) -> i32 {
    let mut base = base;
    let mut _res: u64 = 0;
    let mut s = _parse_integer_fixup_radix(s, &mut base as *mut u32);
    let rv = _parse_integer_limit(s, base, &mut _res as *mut u64, i32::MAX as usize, 0);
    if rv & (1u32 << 31) != 0 {
        return -34;
    }
    if rv == 0 {
        return -22;
    }
    s = s.add(rv as usize);
    if *s == b'\n' {
        s = s.add(1);
    }
    if *s != 0 {
        return -22;
    }
    *res = _res;
    0
}
