#[no_mangle]
pub unsafe extern "C" fn hex_to_bin(ch: u8) -> i32 {
    let c = ch as i32;
    let cu = (ch & 0xdf) as i32;
    let a1 = c.wrapping_sub(0x30).wrapping_add(1) as u32;
    let a2 = ((c.wrapping_sub(0x39).wrapping_sub(1)) & (0x30i32 - 1).wrapping_sub(c)) as u32 >> 8;
    let b1 = cu.wrapping_sub(0x41).wrapping_add(11) as u32;
    let b2 = ((cu.wrapping_sub(0x46).wrapping_sub(1)) & (0x41i32 - 1).wrapping_sub(cu)) as u32 >> 8;
    (0xffff_ffffu32
        .wrapping_add(a1 & a2)
        .wrapping_add(b1 & b2)) as i32
}
