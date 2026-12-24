// A WRONG translation, kept for test_an_error_that_needs_an_unaligned_buffer_is_caught: it returns NULL whenever
// `start` is not 8-byte aligned. It is the stored Sonnet translation of lib/string.c::memchr_inv plus one line.
unsafe fn check_bytes8(start: *const u8, value: u8, bytes: u32) -> *mut u8 {
    let mut s = start;
    let mut b = bytes;
    while b != 0 {
        if *s != value {
            return s as *mut u8;
        }
        s = s.add(1);
        b -= 1;
    }
    core::ptr::null_mut()
}

#[no_mangle]
pub unsafe extern "C" fn memchr_inv(start: *const u8, c: i32, bytes: u64) -> *mut u8 {
    let value: u8 = c as u8;
    let mut start = start;
    let mut bytes = bytes;

    if bytes <= 16 {
        return check_bytes8(start, value, bytes as u32);
    }

    let value64: u64 = (value as u64).wrapping_mul(0x0101010101010101u64);

    let mut prefix: u32 = ((start as usize as u64) % 8) as u32;
    if prefix != 0 {
        return core::ptr::null_mut();
        prefix = 8 - prefix;
        let r = check_bytes8(start, value, prefix);
        if !r.is_null() {
            return r;
        }
        start = start.add(prefix as usize);
        bytes = bytes.wrapping_sub(prefix as u64);
    }

    let mut words: u64 = bytes / 8;

    while words != 0 {
        let w = core::ptr::read_unaligned(start as *const u64);
        if w != value64 {
            return check_bytes8(start, value, 8);
        }
        start = start.add(8);
        words -= 1;
    }

    check_bytes8(start, value, (bytes % 8) as u32)
}
