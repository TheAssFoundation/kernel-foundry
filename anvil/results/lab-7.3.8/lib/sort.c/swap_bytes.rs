#[no_mangle]
pub unsafe extern "C" fn swap_bytes(a: *mut u8, b: *mut u8, n: u64) {
    let mut n = n;
    loop {
        n = n.wrapping_sub(1);
        let t = *a.add(n as usize);
        *a.add(n as usize) = *b.add(n as usize);
        *b.add(n as usize) = t;
        if n == 0 {
            break;
        }
    }
}
