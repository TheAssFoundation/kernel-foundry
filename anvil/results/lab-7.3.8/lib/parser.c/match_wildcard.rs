#[no_mangle]
pub unsafe extern "C" fn match_wildcard(pattern: *const u8, str: *const u8) -> bool {
    let mut pattern = pattern;
    let mut str = str;
    let mut s = str;
    let mut p = pattern;
    let mut star = false;

    while *s != 0 {
        match *p {
            b'?' => {
                s = s.add(1);
                p = p.add(1);
            }
            b'*' => {
                star = true;
                str = s;
                p = p.add(1);
                if *p == 0 {
                    return true;
                }
                pattern = p;
            }
            _ => {
                if *s == *p {
                    s = s.add(1);
                    p = p.add(1);
                } else {
                    if !star {
                        return false;
                    }
                    str = str.add(1);
                    s = str;
                    p = pattern;
                }
            }
        }
    }

    while *p == b'*' {
        p = p.add(1);
    }
    *p == 0
}
