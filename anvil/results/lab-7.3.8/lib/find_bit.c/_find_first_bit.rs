#[no_mangle]
pub unsafe extern "C" fn _find_first_bit(addr: *const u64, size: u64) -> u64 {
    let mut sz: u64 = size;
    let mut idx: u64 = 0;
    while idx.wrapping_mul(64) < sz {
        let val: u64 = *addr.add(idx as usize);
        if val != 0 {
            let x: u64 = idx.wrapping_mul(64).wrapping_add(variable_ffs(val));
            sz = if x < sz { x } else { sz };
            break;
        }
        idx = idx.wrapping_add(1);
    }
    sz
}

#[inline(always)]
fn variable_ffs(word: u64) -> u64 {
    if word == 0 {
        64
    } else {
        word.trailing_zeros() as u64
    }
}
