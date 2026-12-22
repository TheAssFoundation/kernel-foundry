#[no_mangle]
pub unsafe extern "C" fn _find_next_or_bit(addr1: *const u64, addr2: *const u64, nbits: u64, start: u64) -> u64 {
    let sz = nbits;
    if start >= sz {
        return sz;
    }
    let mask: u64 = (!0u64) << (start & 63);
    let mut idx: u64 = start / 64;
    let mut tmp: u64 = (*addr1.add(idx as usize) | *addr2.add(idx as usize)) & mask;
    while tmp == 0 {
        if idx.wrapping_add(1).wrapping_mul(64) >= sz {
            return sz;
        }
        idx = idx.wrapping_add(1);
        tmp = *addr1.add(idx as usize) | *addr2.add(idx as usize);
    }
    let r = idx
        .wrapping_mul(64)
        .wrapping_add(tmp.trailing_zeros() as u64);
    if r < sz {
        r
    } else {
        sz
    }
}
