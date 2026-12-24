#[no_mangle]
pub unsafe extern "C" fn vma_test_atomic_flag(vma: *const u8, bit: i32) -> bool {
    // the only bit allowed here is VMA_MAYBE_GUARD_BIT; the flags word sits at offset 32
    bit == 11 && (*(vma.add(32) as *const u64) >> 11) & 1 != 0
}
