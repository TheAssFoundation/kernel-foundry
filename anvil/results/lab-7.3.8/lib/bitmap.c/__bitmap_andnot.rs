#[no_mangle]
pub unsafe extern "C" fn __bitmap_andnot(dst: *mut u64, bitmap1: *const u64, bitmap2: *const u64, bits: u32) -> bool {
    let lim: u32 = bits / 64;
    let mut result: u64 = 0;
    let mut k: u32 = 0;
    while k < lim {
        let v = *bitmap1.add(k as usize) & !*bitmap2.add(k as usize);
        *dst.add(k as usize) = v;
        result |= v;
        k += 1;
    }
    if bits % 64 != 0 {
        let sh = (bits.wrapping_neg()) & 63;
        let mask: u64 = (!0u64) >> sh;
        let v = *bitmap1.add(k as usize) & !*bitmap2.add(k as usize) & mask;
        *dst.add(k as usize) = v;
        result |= v;
    }
    result != 0
}
