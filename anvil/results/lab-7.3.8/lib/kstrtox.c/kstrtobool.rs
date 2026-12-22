#[no_mangle]
pub unsafe extern "C" fn kstrtobool(s: *const u8, res: *mut u8) -> i32 {
    if s.is_null() {
        return -22;
    }

    match *s {
        b'e' | b'E' | b'y' | b'Y' | b't' | b'T' | b'1' => {
            *res = 1;
            return 0;
        }
        b'd' | b'D' | b'n' | b'N' | b'f' | b'F' | b'0' => {
            *res = 0;
            return 0;
        }
        b'o' | b'O' => {
            match *s.add(1) {
                b'n' | b'N' => {
                    *res = 1;
                    return 0;
                }
                b'f' | b'F' => {
                    *res = 0;
                    return 0;
                }
                _ => {}
            }
        }
        _ => {}
    }

    -22
}
