#[no_mangle]
pub unsafe extern "C" fn ZSTD_decodingBufferSize_min(windowSize: u64, frameContentSize: u64) -> u64 {
    ZSTD_decodingBufferSize_internal(windowSize, frameContentSize, 1u64 << 17)
}

unsafe fn ZSTD_decodingBufferSize_internal(
    windowSize: u64,
    frameContentSize: u64,
    blockSizeMax: u64,
) -> u64 {
    let ws_min: u64 = if windowSize < (1u64 << 17) { windowSize } else { 1u64 << 17 };
    let blockSize: u64 = if ws_min < blockSizeMax { ws_min } else { blockSizeMax };
    let needed_rb_size: u64 = windowSize
        .wrapping_add(blockSize.wrapping_mul(2))
        .wrapping_add(32 * 2);
    let needed_size: u64 = if frameContentSize < needed_rb_size {
        frameContentSize
    } else {
        needed_rb_size
    };
    let min_rb_size: u64 = needed_size;
    if min_rb_size != needed_size {
        return (16u64).wrapping_neg();
    }
    min_rb_size
}
