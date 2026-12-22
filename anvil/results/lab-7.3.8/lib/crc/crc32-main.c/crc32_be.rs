const fn make_table() -> [u32; 256] {
    let mut t = [0u32; 256];
    let mut i = 0usize;
    while i < 256 {
        let mut c: u32 = (i as u32) << 24;
        let mut j = 0;
        while j < 8 {
            if c & 0x8000_0000 != 0 {
                c = (c << 1) ^ 0x04c1_1db7;
            } else {
                c = c << 1;
            }
            j += 1;
        }
        t[i] = c;
        i += 1;
    }
    t
}

static CRC32TABLE_BE: [u32; 256] = make_table();

unsafe fn crc32_be_base(mut crc: u32, mut p: *const u8, mut len: u64) -> u32 {
    while len != 0 {
        len -= 1;
        let b = *p;
        p = p.add(1);
        crc = (crc << 8) ^ CRC32TABLE_BE[(((crc >> 24) ^ (b as u32)) & 0xff) as usize];
    }
    crc
}

#[no_mangle]
pub unsafe extern "C" fn crc32_be(crc: u32, p: *const u8, len: u64) -> u32 {
    crc32_be_base(crc, p, len)
}
