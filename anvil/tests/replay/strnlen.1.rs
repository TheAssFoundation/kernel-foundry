// first attempt: off by one, must be caught and repaired
#[no_mangle]
pub unsafe extern "C" fn strnlen(s: *const u8, count: u64) -> u64 {
    let mut n: u64 = 0;
    while n <= count && *s.add(n as usize) != 0 { n += 1; }
    n
}
