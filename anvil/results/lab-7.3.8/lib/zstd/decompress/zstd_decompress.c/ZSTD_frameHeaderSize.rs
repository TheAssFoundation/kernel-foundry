static ZSTD_FCS_FIELD_SIZE: [u64; 4] = [0, 2, 4, 8];
static ZSTD_DID_FIELD_SIZE: [u64; 4] = [0, 1, 2, 4];

fn zstd_starting_input_length(format: u32) -> u64 {
    if format == 0 { 5 } else { 1 }
}

unsafe fn zstd_frame_header_size_internal(src: *const u8, src_size: u64, format: u32) -> u64 {
    let min_input_size = zstd_starting_input_length(format);
    if src_size < min_input_size {
        return (72u64).wrapping_neg();
    }
    let fhd = *src.add((min_input_size - 1) as usize);
    let dict_id = (fhd & 3) as usize;
    let single_segment = ((fhd >> 5) & 1) as u32;
    let fcs_id = (fhd >> 6) as u32;
    let a = if single_segment == 0 { 1u64 } else { 0u64 };
    let b = if single_segment != 0 && fcs_id == 0 { 1u64 } else { 0u64 };
    min_input_size
        .wrapping_add(a)
        .wrapping_add(ZSTD_DID_FIELD_SIZE[dict_id])
        .wrapping_add(ZSTD_FCS_FIELD_SIZE[fcs_id as usize])
        .wrapping_add(b)
}

#[no_mangle]
pub unsafe extern "C" fn ZSTD_frameHeaderSize(src: *const u8, srcSize: u64) -> u64 {
    zstd_frame_header_size_internal(src, srcSize, 0)
}
