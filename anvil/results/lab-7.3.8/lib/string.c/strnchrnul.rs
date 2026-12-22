#[no_mangle]
pub unsafe extern "C" fn strnchrnul(s: *const u8, count: u64, c: i32) -> *mut u8 {
    let mut s = s;
    let mut count = count;
    let ch = c as u8;
    loop {
        let old = count;
        count = count.wrapping_sub(1);
        if old == 0 {
            break;
        }
        let v = *s;
        if v == 0 || v == ch {
            break;
        }
        s = s.add(1);
    }
    s as *mut u8
}
