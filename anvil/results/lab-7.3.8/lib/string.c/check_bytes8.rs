#[no_mangle]
pub unsafe extern "C" fn check_bytes8(start: *const u8, value: u8, bytes: u32) -> *mut u8 {
    let mut start = start;
    let mut bytes = bytes;
    while bytes != 0 {
        if *start != value {
            return start as *mut u8;
        }
        start = start.add(1);
        bytes -= 1;
    }
    core::ptr::null_mut()
}
