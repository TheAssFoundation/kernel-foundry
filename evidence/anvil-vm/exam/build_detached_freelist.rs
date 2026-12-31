#![no_std]
#![allow(unused, non_snake_case, non_camel_case_types, non_upper_case_globals, unused_unsafe, unsafe_op_in_unsafe_fn)]
extern "C" { fn abort() -> !; }
#[panic_handler]
fn __anvil_panic(_: &core::panic::PanicInfo) -> ! { unsafe { abort() } }
// ---- candidate ----
extern "C" {
    static mut contig_page_data: [u8; 4144];
    #[link_name = "free_large_kmalloc.__already_done"]
    static mut free_large_kmalloc___already_done: u8;
    static mut page_offset_base: u64;
    static mut phys_base: u64;
    static mut vm_node_stat: [u8; 504];
    static mut vmemmap_base: u64;
    fn dump_page(a0: *mut u8, a1: *mut u8);
    fn free_frozen_pages(a0: *mut u8, a1: u32);
}

const KERNEL_TEXT_BASE: u64 = 0xffff_ffff_8000_0000;
const SIZEOF_STRUCT_PAGE: u64 = 64;
const PG_HEAD: u64 = 6;
const PGTY_SLAB: u32 = 0xf5;
const PGTY_LARGE_KMALLOC: u32 = 0xf8;
const NR_SLAB_UNRECLAIMABLE_B: u64 = 6;
const VM_STAT_OFFSET: u64 = 3640;

unsafe fn phys_addr_nodebug(x: u64) -> u64 {
    let y = x.wrapping_sub(KERNEL_TEXT_BASE);
    let add = if x > y {
        phys_base
    } else {
        KERNEL_TEXT_BASE.wrapping_sub(page_offset_base)
    };
    y.wrapping_add(add)
}

unsafe fn virt_to_page_addr(addr: u64) -> u64 {
    let idx = phys_addr_nodebug(addr) >> 12;
    vmemmap_base.wrapping_add(idx.wrapping_mul(SIZEOF_STRUCT_PAGE))
}

unsafe fn compound_head(page: u64) -> u64 {
    let info = (page.wrapping_add(8) as *const u64).read_volatile();
    if info & 1 != 0 {
        info.wrapping_sub(1)
    } else {
        page
    }
}

unsafe fn page_slab(page: u64) -> u64 {
    let head = compound_head(page);
    let pt = (head.wrapping_add(48) as *const u32).read();
    if (pt >> 24) != PGTY_SLAB {
        0
    } else {
        head
    }
}

unsafe fn virt_to_slab(addr: u64) -> u64 {
    page_slab(virt_to_page_addr(addr))
}

unsafe fn compound_order(page: u64) -> u32 {
    let flags = (page as *const u64).read();
    if ((flags >> PG_HEAD) & 1) == 0 {
        return 0;
    }
    let f1 = (page.wrapping_add(64) as *const u64).read();
    (f1 & 0xff) as u32
}

unsafe fn free_large_kmalloc(page: u64, object: u64) {
    let _ = object;
    let order = compound_order(page);
    let pt = (page.wrapping_add(48) as *const u32).read();
    if (pt >> 24) != PGTY_LARGE_KMALLOC {
        dump_page(
            page as *mut u8,
            c"Not a kmalloc allocation".as_ptr() as *mut u8,
        );
        return;
    }
    if order == 0 {
        let fl = core::ptr::addr_of_mut!(free_large_kmalloc___already_done);
        if fl.read() == 0 {
            fl.write(1);
        }
    }
    // kmemleak_free, kasan_kfree_large, kmsan_kfree_large: empty

    // mod_lruvec_page_state(page, NR_SLAB_UNRECLAIMABLE_B, -((1UL << 12) << order))
    let val_long: u64 = 4096u64.wrapping_shl(order).wrapping_neg();
    let mut delta: i32 = val_long as u32 as i32;
    // vmstat_item_in_bytes(NR_SLAB_UNRECLAIMABLE_B) is true
    delta >>= 12;
    let x: u64 = (delta as i64) as u64;

    let pgdat = core::ptr::addr_of_mut!(contig_page_data) as *mut u8;
    let vm_stat_item =
        pgdat.add((VM_STAT_OFFSET + NR_SLAB_UNRECLAIMABLE_B * 8) as usize) as *mut u64;
    vm_stat_item.write(vm_stat_item.read().wrapping_add(x));

    let global_item = (core::ptr::addr_of_mut!(vm_node_stat) as *mut u8)
        .add((NR_SLAB_UNRECLAIMABLE_B * 8) as usize) as *mut u64;
    global_item.write(global_item.read().wrapping_add(x));

    // __ClearPageLargeKmalloc(page)
    let pt2 = (page.wrapping_add(48) as *const u32).read();
    if pt2 != 0xffff_ffffu32 {
        (page.wrapping_add(48) as *mut u32).write(0xffff_ffffu32);
    }

    free_frozen_pages(page as *mut u8, order);
}

unsafe fn set_freepointer(s: *mut u8, object: u64, fp: u64) {
    let off = (s.add(40) as *const u32).read() as u64;
    let addr = object.wrapping_add(off);
    (addr as *mut u64).write(fp);
}

#[no_mangle]
pub unsafe extern "C" fn build_detached_freelist(
    s: *mut u8,
    size: u64,
    p: *mut u8,
    df: *mut u8,
) -> i32 {
    let mut lookahead: i32 = 3;
    let mut size = size;
    let pp = p as *mut *mut u8;

    size = size.wrapping_sub(1);
    let mut object: u64 = pp.add(size as usize).read() as u64;
    let page = virt_to_page_addr(object);
    let slab = page_slab(page);

    if s.is_null() {
        if slab == 0 {
            free_large_kmalloc(page, object);
            (df as *mut u64).write(0);
            return size as i32;
        }
        (df as *mut u64).write(slab);
        let sc = ((slab.wrapping_add(8)) as *const u64).read();
        (df.add(32) as *mut u64).write(sc);
    } else {
        (df as *mut u64).write(slab);
        (df.add(32) as *mut u64).write(s as u64);
    }

    (df.add(8) as *mut u64).write(object);
    (df.add(16) as *mut u64).write(object);
    (df.add(24) as *mut i32).write(1);

    // is_kfence_address() is always false

    let dfs0 = (df.add(32) as *const *mut u8).read();
    set_freepointer(dfs0, object, 0);

    let mut same = size;
    while size != 0 {
        size = size.wrapping_sub(1);
        object = pp.add(size as usize).read() as u64;

        let dslab = (df as *const u64).read();
        if dslab == virt_to_slab(object) {
            let dfs = (df.add(32) as *const *mut u8).read();
            let fl = (df.add(16) as *const u64).read();
            set_freepointer(dfs, object, fl);
            (df.add(16) as *mut u64).write(object);
            let cnt = (df.add(24) as *const i32).read();
            (df.add(24) as *mut i32).write(cnt.wrapping_add(1));
            same = same.wrapping_sub(1);
            if size != same {
                let a = pp.add(size as usize).read();
                let b = pp.add(same as usize).read();
                pp.add(size as usize).write(b);
                pp.add(same as usize).write(a);
            }
            continue;
        }

        lookahead = lookahead.wrapping_sub(1);
        if lookahead == 0 {
            break;
        }
    }

    same as i32
}
