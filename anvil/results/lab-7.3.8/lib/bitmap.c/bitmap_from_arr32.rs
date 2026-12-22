#[no_mangle]
pub unsafe extern "C" fn bitmap_from_arr32(bitmap: *mut u64, buf: *const u32, nbits: u32) {
    let halfwords: u32 = nbits.wrapping_add(31) / 32;
    let mut i: u32 = 0;
    while i < halfwords {
        *bitmap.add((i / 2) as usize) = *buf.add(i as usize) as u64;
        i = i.wrapping_add(1);
        if i < halfwords {
            *bitmap.add((i / 2) as usize) |= (*buf.add(i as usize) as u64) << 32;
        }
        i = i.wrapping_add(1);
    }

    if nbits % 64 != 0 {
        let mask: u64 = (!0u64) >> (nbits.wrapping_neg() & 63);
        *bitmap.add(((halfwords.wrapping_sub(1)) / 2) as usize) &= mask;
    }
}
