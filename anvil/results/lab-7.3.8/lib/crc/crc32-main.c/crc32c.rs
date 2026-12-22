#[inline]
fn crc32c_entry(i: u32) -> u32 {
    let mut c = i;
    let mut k = 0;
    while k < 8 {
        if c & 1 != 0 {
            c = (c >> 1) ^ 0x82F63B78;
        } else {
            c >>= 1;
        }
        k += 1;
    }
    c
}

unsafe fn crc32c_base(mut crc: u32, mut p: *const u8, mut len: u64) -> u32 {
    while len != 0 {
        len -= 1;
        let b = *p;
        p = p.add(1);
        crc = (crc >> 8) ^ crc32c_entry((crc & 255) ^ (b as u32));
    }
    crc
}

#[no_mangle]
pub unsafe extern "C" fn crc32c(crc: u32, p: *const u8, len: u64) -> u32 {
    crc32c_base(crc, p, len)
}
