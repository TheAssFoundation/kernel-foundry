#[no_mangle]
pub unsafe extern "C" fn strnlen(s: *const u8, count: u64) -> u64 {
    let mut count = count;
    let mut n: u64 = 0;
    loop {
        let c = count;
        count = count.wrapping_sub(1);
        if c == 0 {
            break;
        }
        if *s.add(n as usize) == 0 {
            break;
        }
        n = n.wrapping_add(1);
    }
    n
}
