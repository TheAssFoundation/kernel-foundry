#[inline(always)]
fn table_entry(i: u32) -> u32 {
    let mut c = i;
    let mut k = 0;
    while k < 8 {
        if c & 1 != 0 {
            c = (c >> 1) ^ 0xedb88320u32;
        } else {
            c >>= 1;
        }
        k += 1;
    }
    c
}

fn crc32_le_base(mut crc: u32, p: *const u8, len: u64) -> u32 {
    let mut i: u64 = 0;
    while i < len {
        let b = unsafe { *p.add(i as usize) } as u32;
        crc = (crc >> 8) ^ table_entry((crc & 255) ^ b);
        i += 1;
    }
    crc
}

#[no_mangle]
pub unsafe extern "C" fn crc32_le(crc: u32, p: *const u8, len: u64) -> u32 {
    crc32_le_base(crc, p, len)
}
