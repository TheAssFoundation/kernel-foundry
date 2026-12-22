#[inline(always)]
fn __tolower(c: u8) -> u8 {
    let upper = (c >= b'A' && c <= b'Z')
        || (c >= 192 && c <= 214)
        || (c >= 216 && c <= 222);
    if upper {
        c.wrapping_add(32)
    } else {
        c
    }
}

#[no_mangle]
pub unsafe extern "C" fn strcasecmp(s1: *const u8, s2: *const u8) -> i32 {
    let mut p1 = s1;
    let mut p2 = s2;
    let mut c1: i32;
    let mut c2: i32;
    loop {
        c1 = __tolower(*p1) as i32;
        p1 = p1.add(1);
        c2 = __tolower(*p2) as i32;
        p2 = p2.add(1);
        if !(c1 == c2 && c1 != 0) {
            break;
        }
    }
    c1.wrapping_sub(c2)
}
