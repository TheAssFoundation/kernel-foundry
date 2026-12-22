#[no_mangle]
pub unsafe extern "C" fn __bitmap_or(dst: *mut u64, bitmap1: *const u64, bitmap2: *const u64, bits: u32) {
    let nr: u32 = (((bits as u64).wrapping_add(63)) / 64) as u32;
    let mut k: u32 = 0;
    while k < nr {
        *dst.add(k as usize) = *bitmap1.add(k as usize) | *bitmap2.add(k as usize);
        k = k.wrapping_add(1);
    }
}
