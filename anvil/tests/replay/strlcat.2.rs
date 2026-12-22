#[no_mangle]
pub unsafe extern "C" fn strlcat(dest: *mut u8, src: *const u8, count: u64) -> u64 {
    let mut dsize: u64 = 0;
    while *dest.add(dsize as usize) != 0 { dsize += 1; }
    let mut len: u64 = 0;
    while *src.add(len as usize) != 0 { len += 1; }
    let res = dsize.wrapping_add(len);
    if dsize >= count { panic!("BUG"); }
    let d = dest.add(dsize as usize);
    let room = count - dsize;
    if len >= room { len = room - 1; }
    core::ptr::copy_nonoverlapping(src, d, len as usize);
    *d.add(len as usize) = 0;
    res
}
