#[no_mangle]
pub unsafe extern "C" fn strcmp(cs: *const u8, ct: *const u8) -> i32 {
    let mut a = cs;
    let mut b = ct;
    loop {
        let c1: u8 = *a;
        a = a.add(1);
        let c2: u8 = *b;
        b = b.add(1);
        if c1 != c2 {
            return if c1 < c2 { -1 } else { 1 };
        }
        if c1 == 0 {
            break;
        }
    }
    0
}
