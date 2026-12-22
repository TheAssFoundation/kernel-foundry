#[inline(always)]
fn __fls(word: u64) -> u64 {
    63u64 - (word.leading_zeros() as u64)
}

#[no_mangle]
pub unsafe extern "C" fn int_sqrt(x: u64) -> u64 {
    let mut x = x;
    let mut y: u64 = 0;

    if x <= 1 {
        return x;
    }

    let mut m: u64 = 1u64 << (__fls(x) & !1u64);
    while m != 0 {
        let b = y.wrapping_add(m);
        y >>= 1;

        if x >= b {
            x = x.wrapping_sub(b);
            y = y.wrapping_add(m);
        }
        m >>= 2;
    }

    y
}
