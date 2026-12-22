#[inline(always)]
fn variable__ffs(word: u64) -> u64 {
    if word == 0 {
        64
    } else {
        word.trailing_zeros() as u64
    }
}

#[no_mangle]
pub unsafe extern "C" fn _find_next_and_bit(addr1: *const u64, addr2: *const u64, nbits: u64, start: u64) -> u64 {
    let sz: u64 = nbits;
    let s: u64 = start;
    if s >= sz {
        return sz;
    }
    let mask: u64 = (!0u64).wrapping_shl((s & 63) as u32);
    let mut idx: u64 = s / 64;
    let mut tmp: u64 = (*addr1.add(idx as usize) & *addr2.add(idx as usize)) & mask;
    while tmp == 0 {
        if idx.wrapping_add(1).wrapping_mul(64) >= sz {
            return sz;
        }
        idx = idx.wrapping_add(1);
        tmp = *addr1.add(idx as usize) & *addr2.add(idx as usize);
    }
    let x = idx.wrapping_mul(64).wrapping_add(variable__ffs(tmp));
    if x < sz { x } else { sz }
}
