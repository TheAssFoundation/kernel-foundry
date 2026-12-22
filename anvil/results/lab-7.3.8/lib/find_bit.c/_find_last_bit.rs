#[inline(always)]
unsafe fn __fls(word: u64) -> u64 {
    63u64 - (word.leading_zeros() as u64)
}

#[no_mangle]
pub unsafe extern "C" fn _find_last_bit(addr: *const u64, size: u64) -> u64 {
    if size != 0 {
        let mut val: u64 = !0u64 >> (size.wrapping_neg() & 63);
        let mut idx: u64 = size.wrapping_sub(1) / 64;

        loop {
            val &= *addr.add(idx as usize);
            if val != 0 {
                return idx.wrapping_mul(64).wrapping_add(__fls(val));
            }

            val = !0u64;
            let old = idx;
            idx = idx.wrapping_sub(1);
            if old == 0 {
                break;
            }
        }
    }
    size
}
