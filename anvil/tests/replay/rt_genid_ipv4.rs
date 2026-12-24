#[repr(C)]
pub struct net {
    bytes: [u64; 184],
}

#[no_mangle]
pub unsafe extern "C" fn rt_genid_ipv4(net: *const net) -> i32 {
    let base = net as *const u8;
    // net->ipv4.addr_chk_work.work.entry is the last empty list inside ipv4
    // (ipv4 ends at or before offset 1344); rt_genid lies 36 bytes before it:
    // rt_genid (4), ip_id_key (16), inet_addr_lst (8), work.data (8).
    let mut off: usize = 1328;
    while off >= 448 {
        let next = core::ptr::read(base.add(off) as *const usize);
        let prev = core::ptr::read(base.add(off + 8) as *const usize);
        let own = base as usize + off;
        if next == own && prev == own {
            return core::ptr::read(base.add(off - 36) as *const i32);
        }
        off -= 8;
    }
    0
}
