#[no_mangle]
pub unsafe extern "C" fn __bitmap_complement(dst: *mut u64, src: *const u64, bits: u32) {
    let lim: u32 = ((bits as u64).wrapping_add(63) / 64) as u32;
    let mut k: u32 = 0;
    while k < lim {
        *dst.add(k as usize) = !*src.add(k as usize);
        k = k.wrapping_add(1);
    }
}
