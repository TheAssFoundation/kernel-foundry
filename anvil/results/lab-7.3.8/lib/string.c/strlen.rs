#[no_mangle]
pub unsafe extern "C" fn strlen(s: *const u8) -> u64 {
    let mut sc = s;
    while *sc != 0 {
        sc = sc.add(1);
    }
    (sc as usize).wrapping_sub(s as usize) as u64
}
