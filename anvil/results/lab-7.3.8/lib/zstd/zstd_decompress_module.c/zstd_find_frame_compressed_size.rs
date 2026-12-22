extern "C" {
    fn ZSTD_findFrameCompressedSize(src: *const u8, src_size: u64) -> u64;
}

#[no_mangle]
pub unsafe extern "C" fn zstd_find_frame_compressed_size(src: *const u8, src_size: u64) -> u64 {
    ZSTD_findFrameCompressedSize(src, src_size)
}
