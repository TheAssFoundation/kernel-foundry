#[no_mangle]
pub unsafe extern "C" fn parent(i: u64, lsbit: u32, size: u64) -> u64 {
    let mut i = i.wrapping_sub(size);
    let m = i & (lsbit as u64);
    i = i.wrapping_sub(size & m.wrapping_neg());
    i / 2
}
