#[no_mangle]
pub unsafe extern "C" fn memscan(addr: *mut u8, c: i32, size: u64) -> *mut u8 {
    let mut p = addr;
    let mut size = size;
    let ch = c as u8;
    while size != 0 {
        if *p == ch {
            return p;
        }
        p = p.add(1);
        size -= 1;
    }
    p
}
