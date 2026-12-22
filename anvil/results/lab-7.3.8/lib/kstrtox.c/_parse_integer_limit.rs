#[inline(always)]
fn _tolower(c: u8) -> u8 {
    c | 0x20
}

#[inline(always)]
fn __must_check_overflow(overflow: bool) -> bool {
    overflow
}

#[no_mangle]
pub unsafe extern "C" fn _parse_integer_limit(s: *const u8, base: u32, p: *mut u64, max_chars: u64, init: u64) -> u32 {
    let mut rv: u32 = 0;
    let mut overflow: u32 = 0;
    let mut res: u64 = init;
    let mut s = s;

    while (rv as u64) < max_chars {
        let c: u32 = *s as u32;
        let lc: u32 = _tolower(c as u8) as u32;
        let val: u32;

        if c >= '0' as u32 && c <= '9' as u32 {
            val = c.wrapping_sub('0' as u32);
        } else if lc >= 'a' as u32 && lc <= 'f' as u32 {
            val = lc.wrapping_sub('a' as u32).wrapping_add(10);
        } else {
            break;
        }

        if val >= base {
            break;
        }

        if res & (!0u64 << 60) != 0 {
            let (m, o1) = res.overflowing_mul(base as u64);
            res = m;
            let mut ov = __must_check_overflow(o1);
            if !ov {
                let (a, o2) = res.overflowing_add(val as u64);
                res = a;
                ov = __must_check_overflow(o2);
            }
            if ov {
                res = !0u64;
                overflow = 1u32 << 31;
            }
        } else {
            res = res.wrapping_mul(base as u64).wrapping_add(val as u64);
        }

        rv = rv.wrapping_add(1);
        s = s.add(1);
    }
    *p = res;
    rv | overflow
}
