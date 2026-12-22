#[no_mangle]
pub unsafe extern "C" fn strcat(dest: *mut u8, src: *const u8) -> *mut u8 {
    let tmp = dest;
    let mut d = dest;
    let mut s = src;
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
    }
    tmp
}
