#[no_mangle]
pub unsafe extern "C" fn memcmp(cs: *const u8, ct: *const u8, count: u64) -> i32 {
    let mut count = count;
    let mut p1 = cs;
    let mut p2 = ct;
    let mut res: i32 = 0;

    if count >= 8 {
        loop {
            let a = core::ptr::read_unaligned(p1 as *const u64);
            let b = core::ptr::read_unaligned(p2 as *const u64);
            if a != b {
                break;
            }
            p1 = p1.add(8);
            p2 = p2.add(8);
            count -= 8;
            if !(count >= 8) {
                break;
            }
        }
    }

    while count > 0 {
        res = (*p1 as i32) - (*p2 as i32);
        if res != 0 {
            break;
        }
        p1 = p1.add(1);
        p2 = p2.add(1);
        count -= 1;
    }
    res
}
