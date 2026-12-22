#[no_mangle]
pub unsafe extern "C" fn __bitmap_or_equal(bitmap1: *const u64, bitmap2: *const u64, bitmap3: *const u64, bits: u32) -> bool {
    let lim: u32 = bits / 64;
    let mut k: u32 = 0;
    while k < lim {
        if (*bitmap1.add(k as usize) | *bitmap2.add(k as usize)) != *bitmap3.add(k as usize) {
            return false;
        }
        k += 1;
    }

    if bits % 64 == 0 {
        return true;
    }

    let tmp: u64 = (*bitmap1.add(k as usize) | *bitmap2.add(k as usize)) ^ *bitmap3.add(k as usize);
    let shift: u32 = bits.wrapping_neg() & 63;
    (tmp & (u64::MAX >> shift)) == 0
}
