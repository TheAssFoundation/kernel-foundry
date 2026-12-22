extern "C" {
    fn kstrtoull(s: *const u8, base: u32, res: *mut u64) -> i32;
}

#[inline(always)]
fn tolower_c(c: u8) -> u8 {
    c | 0x20
}

#[inline(always)]
fn isxdigit_c(c: u8) -> bool {
    (c >= b'0' && c <= b'9') || (c >= b'a' && c <= b'f') || (c >= b'A' && c <= b'F')
}

unsafe fn parse_integer_fixup_radix(s: *const u8, base: &mut u32) -> *const u8 {
    let mut s = s;
    if *base == 0 {
        if *s == b'0' {
            if tolower_c(*s.add(1)) == b'x' && isxdigit_c(*s.add(2)) {
                *base = 16;
            } else {
                *base = 8;
            }
        } else {
            *base = 10;
        }
    }
    if *base == 16 && *s == b'0' && tolower_c(*s.add(1)) == b'x' {
        s = s.add(2);
    }
    s
}

unsafe fn parse_integer_limit(
    s: *const u8,
    base: u32,
    p: *mut u64,
    max_chars: usize,
    init: u64,
) -> u32 {
    let mut s = s;
    let mut res: u64 = init;
    let mut rv: u32 = 0;
    let mut remaining = max_chars;
    while remaining != 0 {
        remaining -= 1;
        let c: u32 = *s as u32;
        let lc: u32 = c | 0x20;
        let val: u32;
        if c >= b'0' as u32 && c <= b'9' as u32 {
            val = c - b'0' as u32;
        } else if lc >= b'a' as u32 && lc <= b'f' as u32 {
            val = lc - b'a' as u32 + 10;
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
    let mut r: u64 = 0;
    let mut s = parse_integer_fixup_radix(s, &mut base);
    let rv = parse_integer_limit(s, base, &mut r, i32::MAX as usize, 0);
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
    *res = r;
    0
}

#[no_mangle]
pub unsafe extern "C" fn kstrtoll(s: *const u8, base: u32, res: *mut u64) -> i32 {
    let mut tmp: u64 = 0;
    if *s == b'-' {
        let rv = _kstrtoull(s.add(1), base, &mut tmp);
        if rv < 0 {
            return rv;
        }
        if (tmp.wrapping_neg() as i64) > 0 {
            return -34;
        }
        *res = tmp.wrapping_neg();
    } else {
        let rv = kstrtoull(s, base, &mut tmp);
        if rv < 0 {
            return rv;
        }
        if (tmp as i64) < 0 {
            return -34;
        }
        *res = tmp;
    }
    0
}
