#[no_mangle]
pub unsafe extern "C" fn strcpy(dest: *mut u8, src: *const u8) -> *mut u8 {
    let tmp = dest;
    let mut d = dest;
    let mut s = src;
    loop {
        let c = *s;
        *d = c;
        d = d.add(1);
        s = s.add(1);
        if c == 0 {
            break;
        }
    }
    tmp
}
