fn int_pow(mut base: u64, mut exp: u32) -> u64 {
    let mut result: u64 = 1;
    while exp != 0 {
        if exp & 1 != 0 {
            result = result.wrapping_mul(base);
        }
        exp >>= 1;
        base = base.wrapping_mul(base);
    }
    result
}

unsafe fn parse_integer_limit(
    mut s: *const u8,
    base: u32,
    p: *mut u64,
    mut max_chars: usize,
    init: u64,
) -> u32 {
    let mut res: u64 = init;
    let mut rv: u32 = 0;
    while max_chars != 0 {
        max_chars -= 1;
        let c: u32 = *s as u32;
        let lc: u32 = c | 0x20;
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
        if res & (u64::MAX << 60) != 0 {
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

fn isdigit(c: i32) -> bool {
    '0' as i32 <= c && c <= '9' as i32
}

unsafe fn _kstrtoudec64(mut s: *const u8, scale: u32, res: *mut u64) -> i32 {
    let mut r: u64 = 0;
    let rv_int = parse_integer_limit(s, 10, &mut r as *mut u64, 0x7fff_ffff, 0);
    if rv_int & (1u32 << 31) != 0 {
        return -34;
    }
    s = s.add(rv_int as usize);
    if *s == b'.' {
        s = s.add(1);
    }
    let init = r;
    let rv_frac = parse_integer_limit(s, 10, &mut r as *mut u64, scale as usize, init);
    if rv_frac & (1u32 << 31) != 0 {
        return -34;
    }
    s = s.add(rv_frac as usize);
    if rv_int == 0 && rv_frac == 0 && !isdigit(*s as i32) {
        return -22;
    }
    while isdigit(*s as i32) {
        s = s.add(1);
    }
    if *s == b'\n' {
        s = s.add(1);
    }
    if *s != 0 {
        return -22;
    }
    if r != 0 {
        let d = scale.wrapping_sub(rv_frac);
        if d > 19 {
            return -34;
        }
        match r.checked_mul(int_pow(10, d)) {
            Some(v) => r = v,
            None => return -34,
        }
    }
    *res = r;
    0
}

#[no_mangle]
pub unsafe extern "C" fn kstrtoudec64(s: *const u8, scale: u32, res: *mut u64) -> i32 {
    let mut s = s;
    if *s == b'+' {
        s = s.add(1);
    }
    _kstrtoudec64(s, scale, res)
}
