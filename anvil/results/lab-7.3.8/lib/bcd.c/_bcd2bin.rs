#[no_mangle]
pub unsafe extern "C" fn _bcd2bin(val: u8) -> u32 {
    ((val & 0x0f) as u32).wrapping_add(((val >> 4) as u32).wrapping_mul(10))
}
