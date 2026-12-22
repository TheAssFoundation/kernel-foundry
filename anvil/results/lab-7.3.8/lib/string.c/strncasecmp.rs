#[inline(always)]
fn tolower_k(c: u8) -> u8 {
    let upper = (c >= b'A' && c <= b'Z') || (c >= 192 && c <= 222 && c != 215);
    if upper {
        c.wrapping_add(32)
    } else {
        c
    }
}

#[no_mangle]
pub unsafe extern "C" fn strncasecmp(s1: *const u8, s2: *const u8, len: u64) -> i32 {
    if len == 0 {
        return 0;
    }
    let mut len = len;
    let mut p1 = s1;
    let mut p2 = s2;
    let mut c1: u8;
    let mut c2: u8;
    loop {
        c1 = *p1;
        p1 = p1.add(1);
        c2 = *p2;
        p2 = p2.add(1);
        if c1 == 0 || c2 == 0 {
            break;
        }
        if c1 != c2 {
            c1 = tolower_k(c1);
            c2 = tolower_k(c2);
            if c1 != c2 {
                break;
            }
        }
        len = len.wrapping_sub(1);
        if len == 0 {
            break;
        }
    }
    (c1 as i32) - (c2 as i32)
}
