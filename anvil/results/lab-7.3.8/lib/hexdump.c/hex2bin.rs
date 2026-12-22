extern "C" {
    fn hex_to_bin(ch: u8) -> i32;
}

#[no_mangle]
pub unsafe extern "C" fn hex2bin(dst: *mut u8, src: *const u8, count: u64) -> i32 {
    let mut dst = dst;
    let mut src = src;
    let mut count = count;
    while count != 0 {
        count = count.wrapping_sub(1);
        let hi = hex_to_bin(*src);
        src = src.add(1);
        if hi < 0 {
            return -22;
        }
        let lo = hex_to_bin(*src);
        src = src.add(1);
        if lo < 0 {
            return -22;
        }
        *dst = ((hi << 4) | lo) as u8;
        dst = dst.add(1);
    }
    0
}
