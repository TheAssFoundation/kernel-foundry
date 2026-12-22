#[no_mangle]
pub unsafe extern "C" fn strncat(dest: *mut u8, src: *const u8, count: u64) -> *mut u8 {
    let tmp = dest;
    let mut d = dest;
    let mut s = src;
    let mut count = count;

    if count != 0 {
        while *d != 0 {
            d = d.add(1);
        }
        loop {
            let c = *s;
            s = s.add(1);
            *d = c;
            d = d.add(1);
            if c == 0 {
                break;
            }
            count = count.wrapping_sub(1);
            if count == 0 {
                *d = 0;
                break;
            }
        }
    }
    tmp
}
