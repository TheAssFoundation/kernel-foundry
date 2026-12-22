#[no_mangle]
pub unsafe extern "C" fn bitmap_to_arr32(buf: *mut u32, bitmap: *const u64, nbits: u32) {
    let halfwords: u32 = nbits.wrapping_add(31) / 32;
    let mut i: u32 = 0;
    while i < halfwords {
        *buf.add(i as usize) = (*bitmap.add((i / 2) as usize) & 0xFFFF_FFFFu64) as u32;
        i = i.wrapping_add(1);
        if i < halfwords {
            *buf.add(i as usize) = (*bitmap.add((i / 2) as usize) >> 32) as u32;
        }
        i = i.wrapping_add(1);
    }

    if nbits % 64 != 0 {
        let idx = halfwords.wrapping_sub(1) as usize;
        let sh = nbits.wrapping_neg() & 31;
        *buf.add(idx) &= u32::MAX >> sh;
    }
}
