extern "C" {
    fn ZSTD_estimateDStreamSize(max_window_size: u64) -> u64;
}

#[no_mangle]
pub unsafe extern "C" fn zstd_dstream_workspace_bound(max_window_size: u64) -> u64 {
    ZSTD_estimateDStreamSize(max_window_size)
}
