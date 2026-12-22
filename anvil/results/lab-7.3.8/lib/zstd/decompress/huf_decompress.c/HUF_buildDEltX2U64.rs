fn mem_is_little_endian() -> u32 {
    1
}

fn huf_build_delt_x2_u32(symbol: u32, nb_bits: u32, base_seq: u32, level: i32) -> u32 {
    let seq: u32;
    if mem_is_little_endian() != 0 {
        seq = if level == 1 {
            symbol
        } else {
            base_seq.wrapping_add(symbol.wrapping_shl(8))
        };
        seq.wrapping_add(nb_bits.wrapping_shl(16))
            .wrapping_add((level as u32).wrapping_shl(24))
    } else {
        seq = if level == 1 {
            symbol.wrapping_shl(8)
        } else {
            base_seq.wrapping_shl(8).wrapping_add(symbol)
        };
        seq.wrapping_shl(16)
            .wrapping_add(nb_bits.wrapping_shl(8))
            .wrapping_add(level as u32)
    }
}

#[no_mangle]
pub unsafe extern "C" fn HUF_buildDEltX2U64(symbol: u32, nbBits: u32, baseSeq: u16, level: i32) -> u64 {
    let d = huf_build_delt_x2_u32(symbol, nbBits, baseSeq as u32, level);
    (d as u64).wrapping_add((d as u64) << 32)
}
