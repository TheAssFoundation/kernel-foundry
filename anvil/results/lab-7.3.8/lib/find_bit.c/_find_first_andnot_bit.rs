#[inline(always)]
fn variable__ffs(word: u64) -> u64 {
    if word == 0 {
        64
    } else {
        word.trailing_zeros() as u64
    }
}

#[no_mangle]
pub unsafe extern "C" fn _find_first_andnot_bit(addr1: *const u64, addr2: *const u64, size: u64) -> u64 {
    let mut sz: u64 = size;
    let mut idx: u64 = 0;
    while idx.wrapping_mul(64) < sz {
        let val: u64 = *addr1.add(idx as usize) & !*addr2.add(idx as usize);
        if val != 0 {
            let x = idx.wrapping_mul(64).wrapping_add(variable__ffs(val));
            sz = if x < sz { x } else { sz };
            break;
        }
        idx = idx.wrapping_add(1);
    }
    sz
}
