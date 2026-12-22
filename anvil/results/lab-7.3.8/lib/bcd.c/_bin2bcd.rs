#[no_mangle]
pub unsafe extern "C" fn _bin2bcd(val: u32) -> u8 {
    let t: u32 = val.wrapping_mul(103) >> 10;
    ((t << 4) | val.wrapping_sub(t.wrapping_mul(10))) as u8
}
