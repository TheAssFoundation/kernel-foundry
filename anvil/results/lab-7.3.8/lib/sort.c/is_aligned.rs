#[no_mangle]
pub unsafe extern "C" fn is_aligned(base: *const u8, size: u64, align: u8) -> bool {
    let _ = base;
    let lsbits: u8 = size as u8;
    let mask: i32 = (align as i32).wrapping_sub(1);
    ((lsbits as i32) & mask) == 0
}
