#[inline(always)]
unsafe fn get_unaligned_le32(p: *const u8) -> u32 {
    let b0 = *p as u32;
    let b1 = *p.add(1) as u32;
    let b2 = *p.add(2) as u32;
    let b3 = *p.add(3) as u32;
    b0 | (b1 << 8) | (b2 << 16) | (b3 << 24)
}

#[inline(always)]
unsafe fn MEM_readLE32(mem_ptr: *const u8) -> u32 {
    get_unaligned_le32(mem_ptr)
}

#[no_mangle]
pub unsafe extern "C" fn ZSTD_isFrame(buffer: *const u8, size: u64) -> u32 {
    if size < 4 {
        return 0;
    }
    let magic: u32 = MEM_readLE32(buffer);
    if magic == 0xFD2FB528 {
        return 1;
    }
    if (magic & 0xFFFFFFF0) == 0x184D2A50 {
        return 1;
    }
    0
}
