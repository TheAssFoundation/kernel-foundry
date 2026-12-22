#[no_mangle]
pub unsafe extern "C" fn __bitmap_xor(dst: *mut u64, bitmap1: *const u64, bitmap2: *const u64, bits: u32) {
    let nr: u64 = ((bits as u64).wrapping_add(63)) / 64;
    let mut k: u64 = 0;
    while k < nr {
        let i = k as usize;
        *dst.add(i) = *bitmap1.add(i) ^ *bitmap2.add(i);
        k += 1;
    }
}
