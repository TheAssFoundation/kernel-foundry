#[no_mangle]
pub unsafe extern "C" fn __bitmap_replace(dst: *mut u64, old: *const u64, new: *const u64, mask: *const u64, nbits: u32) {
    let nr: u32 = ((nbits as u64 + 63) / 64) as u32;
    let mut k: u32 = 0;
    while k < nr {
        let i = k as usize;
        let m = *mask.add(i);
        *dst.add(i) = (*old.add(i) & !m) | (*new.add(i) & m);
        k += 1;
    }
}
