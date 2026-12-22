#[no_mangle]
pub unsafe extern "C" fn ZSTD_startingInputLength(format: u32) -> u64 {
    let starting_input_length: u64 = if format == 0 { 5 } else { 1 };
    starting_input_length
}
