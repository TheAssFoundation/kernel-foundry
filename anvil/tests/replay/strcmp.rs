// always wrong: compares as signed bytes. Must end as exhausted, never as verified.
#[no_mangle]
pub unsafe extern "C" fn strcmp(cs: *const u8, ct: *const u8) -> i32 {
    let mut i = 0usize;
    loop {
        let c1 = *cs.add(i) as i8;
        let c2 = *ct.add(i) as i8;
        if c1 != c2 { return if c1 < c2 { -1 } else { 1 }; }
        if c1 == 0 { return 0; }
        i += 1;
    }
}
