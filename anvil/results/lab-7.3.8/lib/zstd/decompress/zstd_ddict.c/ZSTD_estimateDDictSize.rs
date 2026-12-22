#[no_mangle]
pub unsafe extern "C" fn ZSTD_estimateDDictSize(dictSize: u64, dictLoadMethod: u32) -> u64 {
    let base: u64 = 27352;
    base.wrapping_add(if dictLoadMethod == 1 { 0 } else { dictSize })
}
