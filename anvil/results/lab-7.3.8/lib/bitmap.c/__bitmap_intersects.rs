#[no_mangle]
pub unsafe extern "C" fn __bitmap_intersects(bitmap1: *const u64, bitmap2: *const u64, bits: u32) -> bool {
    let lim: u32 = bits / 64;
    let mut k: u32 = 0;
    while k < lim {
        if (*bitmap1.add(k as usize) & *bitmap2.add(k as usize)) != 0 {
            return true;
        }
        k = k.wrapping_add(1);
    }

    if bits % 64 != 0 {
        let shift: u32 = bits.wrapping_neg() & 63;
        let mask: u64 = (!0u64) >> shift;
        if ((*bitmap1.add(k as usize) & *bitmap2.add(k as usize)) & mask) != 0 {
            return true;
        }
    }
    false
}
