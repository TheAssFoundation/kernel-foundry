#[no_mangle]
pub unsafe extern "C" fn kstrtoull(s: *const u8, base: u32, res: *mut u64) -> i32 {
    let mut s = s;
    if *s == b'+' {
        s = s.add(1);
    }
    _kstrtoull(s, base, res)
}

unsafe fn _parse_integer_fixup_radix(s: *const u8, base: &mut u32) -> *const u8 {
    let mut s = s;
    if *base == 0 {
        if *s == b'0' {
            let c1 = *s.add(1);
            if (c1 | 0x20) == b'x' && (*s.add(2)).is_ascii_hexdigit() {
                *base = 16;
            } else {
                *base = 8;
            }
        } else {
            *base = 10;
        }
    }
    if *base == 16 && *s == b'0' && (*s.add(1) | 0x20) == b'x' {
        s = s.add(2);
    }
    s
}

unsafe fn _parse_integer_limit(
    s: *const u8,
    base: u32,
    p: *mut u64,
    max_chars: usize,
    init: u64,
) -> u32 {
    let mut s = s;
    let mut res: u64 = init;
    let mut rv: u32 = 0;
    let mut max = max_chars;
    while max != 0 {
        max -= 1;
        let c = *s as u32;
        let lc = c | 0x20;
        let val: u32;
        if c >= '0' as u32 && c <= '9' as u32 {
            val = c - '0' as u32;
        } else if lc >= 'a' as u32 && lc <= 'f' as u32 {
            val = lc - 'a' as u32 + 10;
        } else {
            break;
        }
        if val >= base {
            break;
        }
        if res & (!0u64 << 60) != 0 {
            if res > (u64::MAX - val as u64) / (base as u64) {
                rv |= 1u32 << 31;
            }
        }
        res = res.wrapping_mul(base as u64).wrapping_add(val as u64);
        rv = rv.wrapping_add(1);
        s = s.add(1);
    }
    *p = res;
    rv
}

unsafe fn _kstrtoull(s: *const u8, base: u32, res: *mut u64) -> i32 {
    let mut base = base;
    let mut _res: u64 = 0;
    let mut s = _parse_integer_fixup_radix(s, &mut base);
    let rv = _parse_integer_limit(s, base, &mut _res, 0x7fff_ffff, 0);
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
