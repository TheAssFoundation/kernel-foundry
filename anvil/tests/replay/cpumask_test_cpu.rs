#[repr(C)]
pub struct cpumask {
    bits: [u64; 1],
}

#[inline(always)]
fn cpu_max_bits_warn(_cpu: u32, _bits: u32) {}

#[inline(always)]
fn cpumask_check(cpu: u32) -> u32 {
    cpu_max_bits_warn(cpu, 1);
    cpu
}

#[inline(always)]
unsafe fn const_test_bit(nr: u64, addr: *const u64) -> bool {
    let p = addr.wrapping_add((nr / 64) as usize);
    let mask = 1u64 << (nr % 64);
    let val = core::ptr::read_volatile(p);
    (val & mask) != 0
}

#[inline(always)]
fn kasan_check_read(_p: *const u8, _size: u32) -> bool {
    true
}

#[inline(always)]
fn kcsan_check_access(_ptr: *const u8, _size: usize, _type: i32) {}

#[inline(always)]
fn instrument_atomic_check_alignment(_v: *const u8, _size: usize) {}

#[inline(always)]
fn instrument_atomic_read(v: *const u8, size: usize) {
    kasan_check_read(v, size as u32);
    kcsan_check_access(v, size, 1 << 2);
    instrument_atomic_check_alignment(v, size);
}

#[inline(always)]
unsafe fn constant_test_bit(nr: i64, addr: *const u64) -> bool {
    ((1u64 << (nr & 63)) & core::ptr::read_volatile(addr.wrapping_offset((nr >> 6) as isize))) != 0
}

#[inline(always)]
unsafe fn variable_test_bit(nr: i64, addr: *const u64) -> bool {
    let oldbit: u8;
    core::arch::asm!(
        "bt qword ptr [{addr}], {nr}",
        "setc {out}",
        addr = in(reg) addr,
        nr = in(reg) nr,
        out = out(reg_byte) oldbit,
        options(nostack)
    );
    oldbit != 0
}

#[inline(always)]
unsafe fn arch_test_bit(nr: u64, addr: *const u64) -> bool {
    variable_test_bit(nr as i64, addr)
}

#[inline(always)]
unsafe fn _test_bit(nr: u64, addr: *const u64) -> bool {
    instrument_atomic_read(addr.wrapping_add((nr / 64) as usize) as *const u8, 8);
    arch_test_bit(nr, addr)
}

#[no_mangle]
pub unsafe extern "C" fn cpumask_test_cpu(cpu: i32, cpumask: *const cpumask) -> bool {
    let bits = core::ptr::addr_of!((*cpumask).bits) as *const u64;
    _test_bit(cpumask_check(cpu as u32) as u64, bits)
}
