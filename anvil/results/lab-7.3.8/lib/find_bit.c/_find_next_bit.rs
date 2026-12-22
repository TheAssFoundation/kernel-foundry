#[inline(always)]
fn variable__ffs(word: u64) -> u64 {
    // tzcnt: returns 64 for zero input
    word.trailing_zeros() as u64
}

#[no_mangle]
pub unsafe extern "C" fn _find_next_bit(addr: *const u64, nbits: u64, start: u64) -> u64 {
    let sz = nbits;
    if start >= sz {
        return sz;
    }
    let mask: u64 = (!0u64).wrapping_shl((start & 63) as u32);
    let mut idx: u64 = start / 64;
    let mut tmp: u64 = *addr.add(idx as usize) & mask;
    while tmp == 0 {
        if idx.wrapping_add(1).wrapping_mul(64) >= sz {
            return sz;
        }
        idx = idx.wrapping_add(1);
        tmp = *addr.add(idx as usize);
    }
    let x = idx.wrapping_mul(64).wrapping_add(variable__ffs(tmp));
    if x < sz { x } else { sz }
}
