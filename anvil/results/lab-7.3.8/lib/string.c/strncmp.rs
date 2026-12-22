#[no_mangle]
pub unsafe extern "C" fn strncmp(cs: *const u8, ct: *const u8, count: u64) -> i32 {
    let mut cs = cs;
    let mut ct = ct;
    let mut count = count;
    while count != 0 {
        let c1: u8 = *cs;
        cs = cs.add(1);
        let c2: u8 = *ct;
        ct = ct.add(1);
        if c1 != c2 {
            return if c1 < c2 { -1 } else { 1 };
        }
        if c1 == 0 {
            break;
        }
        count -= 1;
    }
    0
}
