#[repr(C)]
pub struct __genradix {
    pub root: *mut u8,
}

#[repr(C)]
pub struct genradix_node {
    pub children: [*mut genradix_node; 64],
}

const DEPTH_MASK: usize = 15;

fn fls64(x: u64) -> i32 {
    if x == 0 {
        0
    } else {
        64 - x.leading_zeros() as i32
    }
}

fn ilog2_u64(n: u64) -> i32 {
    fls64(n) - 1
}

fn genradix_depth_shift(depth: u32) -> i32 {
    9i32.wrapping_add(6u32.wrapping_mul(depth) as i32)
}

#[no_mangle]
pub unsafe extern "C" fn __genradix_ptr(radix: *mut __genradix, offset: u64) -> *mut u8 {
    let r = core::ptr::read_volatile(&(*radix).root) as usize;
    let mut n = (r & !DEPTH_MASK) as *mut genradix_node;
    let level = (r & DEPTH_MASK) as u32;
    let mut shift = genradix_depth_shift(level) as u32;
    let mut offset = offset;
    if ilog2_u64(offset) >= genradix_depth_shift(level) {
        return core::ptr::null_mut();
    }
    while !n.is_null() && shift > 9 {
        shift = shift.wrapping_sub(6);
        let idx = offset.wrapping_shr(shift) as usize;
        n = *(*n).children.as_ptr().add(idx);
        offset &= 1u64.wrapping_shl(shift).wrapping_sub(1);
    }
    if !n.is_null() {
        (n as *mut u8).add(offset as usize)
    } else {
        core::ptr::null_mut()
    }
}
