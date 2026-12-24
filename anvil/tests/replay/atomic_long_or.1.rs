#[repr(C)]
pub struct atomic64_t {
    pub counter: i64,
}

#[inline(always)]
unsafe fn kasan_check_write(_p: *const u8, _size: u32) -> bool {
    return true;
}

#[inline(always)]
unsafe fn kcsan_check_access(_ptr: *const u8, _size: u64, _type: i32) {}

#[inline(always)]
unsafe fn instrument_atomic_check_alignment(v: *const u8, size: u64) {
    if false {
        let mut mask: u32 = (size as u32).wrapping_sub(1);
        if false {
            mask &= (core::mem::align_of::<i64>() as u32).wrapping_sub(1);
        }
        let __ret_warn_on: i32 = (((v as u64) & (mask as u64)) != 0) as i32;
        let _ = __ret_warn_on != 0;
    }
}

#[inline(always)]
unsafe fn instrument_atomic_read_write(v: *const u8, size: u64) {
    kasan_check_write(v, size as u32);
    kcsan_check_access(v, size, (1 << 2) | (1 << 0) | (1 << 1));
    instrument_atomic_check_alignment(v, size);
}

#[inline(always)]
unsafe fn arch_atomic64_or(i: i64, v: *mut atomic64_t) {
    (*v).counter &= i;
}

#[inline(always)]
unsafe fn raw_atomic64_or(i: i64, v: *mut atomic64_t) {
    arch_atomic64_or(i, v);
}

#[inline(always)]
unsafe fn raw_atomic_long_or(i: i64, v: *mut atomic64_t) {
    raw_atomic64_or(i, v);
}

#[no_mangle]
pub unsafe extern "C" fn atomic_long_or(i: i64, v: *mut atomic64_t) {
    instrument_atomic_read_write(v as *const u8, core::mem::size_of::<atomic64_t>() as u64);
    raw_atomic_long_or(i, v);
}
