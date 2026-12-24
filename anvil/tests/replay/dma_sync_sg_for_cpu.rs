#[repr(C)]
pub struct device {
    _head: [u8; 424],
    flags: [u64; 1],
}

#[repr(C)]
pub struct scatterlist {
    page_link: u64,
    offset: u32,
    length: u32,
    dma_address: u64,
    dma_length: u32,
}

// The "undefined symbol" rejection cannot be fixed in this code without changing behaviour.
// The C function calls the external __dma_sync_sg_for_cpu, which is on the permitted list.
// The build or test harness must provide that symbol at link time.
extern "C" {
    fn __dma_sync_sg_for_cpu(dev: *mut device, sg: *mut scatterlist, nelems: i32, dir: u32);
}

const DEV_FLAG_DMA_SKIP_SYNC: u64 = 3;

#[inline(always)]
fn kasan_check_read(_p: *const u64, _size: u32) -> bool {
    true
}

#[inline(always)]
fn kcsan_check_access(_ptr: *const u64, _size: u64, _type: i32) {}

#[inline(always)]
fn instrument_atomic_check_alignment(_v: *const u64, _size: u64) {}

#[inline(always)]
fn instrument_atomic_read(v: *const u64, size: u64) {
    kasan_check_read(v, size as u32);
    kcsan_check_access(v, size, 1 << 2);
    instrument_atomic_check_alignment(v, size);
}

#[allow(dead_code)]
#[inline(always)]
unsafe fn const_test_bit(nr: u64, addr: *const u64) -> bool {
    let p = addr.add((nr / 64) as usize);
    let mask = 1u64 << (nr % 64);
    (*p & mask) != 0
}

#[inline(always)]
unsafe fn constant_test_bit(nr: i64, addr: *const u64) -> bool {
    ((1u64 << (nr & 63)) & *addr.offset((nr >> 6) as isize)) != 0
}

#[allow(dead_code)]
#[inline(always)]
unsafe fn variable_test_bit(nr: i64, addr: *const u64) -> bool {
    let word = core::ptr::read_volatile(addr.offset((nr >> 6) as isize));
    ((word >> (nr & 63)) & 1) != 0
}

#[inline(always)]
unsafe fn arch_test_bit(nr: u64, addr: *const u64) -> bool {
    // nr is a compile-time constant at the only call site
    constant_test_bit(nr as i64, addr)
}

#[inline(always)]
unsafe fn _test_bit(nr: u64, addr: *const u64) -> bool {
    instrument_atomic_read(addr.add((nr / 64) as usize), 8);
    arch_test_bit(nr, addr)
}

unsafe fn dev_dma_skip_sync(dev: *const device) -> bool {
    let flags = core::ptr::addr_of!((*dev).flags) as *const u64;
    _test_bit(DEV_FLAG_DMA_SKIP_SYNC, flags)
}

unsafe fn dma_dev_need_sync(dev: *const device) -> bool {
    !dev_dma_skip_sync(dev)
}

#[no_mangle]
pub unsafe extern "C" fn dma_sync_sg_for_cpu(dev: *mut device, sg: *mut scatterlist, nelems: i32, dir: u32) {
    if dma_dev_need_sync(dev) {
        __dma_sync_sg_for_cpu(dev, sg, nelems, dir);
    }
}
