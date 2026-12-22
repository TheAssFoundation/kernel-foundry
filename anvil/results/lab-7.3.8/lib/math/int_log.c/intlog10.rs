extern "C" {
    fn intlog2(value: u32) -> u32;
}

#[no_mangle]
pub unsafe extern "C" fn intlog10(value: u32) -> u32 {
    if value == 0 {
        return 0;
    }

    let log: u64 = intlog2(value) as u64;

    (log.wrapping_mul(646456993) >> 31) as u32
}
