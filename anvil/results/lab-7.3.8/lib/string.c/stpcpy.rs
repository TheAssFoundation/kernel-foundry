#[no_mangle]
pub unsafe extern "C" fn stpcpy(dest: *mut u8, src: *const u8) -> *mut u8 {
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
    d.sub(1)
}
