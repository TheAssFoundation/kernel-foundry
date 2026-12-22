#[inline(always)]
unsafe fn load_unaligned_zeropad(addr: *const u8) -> u64 {
    core::ptr::read_unaligned(addr as *const u64)
}

#[inline(always)]
fn has_zero(a: u64, bits: &mut u64, one_bits: u64, high_bits: u64) -> u64 {
    let mask = (a.wrapping_sub(one_bits) & !a) & high_bits;
    *bits = mask;
    mask
}

#[inline(always)]
fn prep_zero_mask(_a: u64, bits: u64) -> u64 {
    bits
}

#[inline(always)]
fn zero_bytemask(bits: u64) -> u64 {
    let b = bits.wrapping_sub(1) & !bits;
    b >> 7
}

#[inline(always)]
fn variable__ffs(word: u64) -> u64 {
    word.trailing_zeros() as u64
}

#[no_mangle]
pub unsafe extern "C" fn sized_strscpy(dest: *mut u8, src: *const u8, count: u64) -> i64 {
    let one_bits: u64 = (!0u64 / 0xff).wrapping_mul(0x01);
    let high_bits: u64 = (!0u64 / 0xff).wrapping_mul(0x80);
    let mut count = count;
    let mut max: u64 = count;
    let mut res: i64 = 0;

    if count == 0 || count > 0x7fff_ffff {
        return -7;
    }

    while max >= 8 {
        let mut c = load_unaligned_zeropad(src.offset(res as isize));
        let mut data: u64 = 0;
        if has_zero(c, &mut data, one_bits, high_bits) != 0 {
            data = prep_zero_mask(c, data);
            core::ptr::write_unaligned(
                dest.offset(res as isize) as *mut u64,
                c & zero_bytemask(data),
            );
            return res.wrapping_add((variable__ffs(data) >> 3) as i64);
        }
        count = count.wrapping_sub(8);
        if count == 0 {
            c &= !0u64 >> 8;
            core::ptr::write_unaligned(dest.offset(res as isize) as *mut u64, c);
            return -7;
        }
        core::ptr::write_unaligned(dest.offset(res as isize) as *mut u64, c);
        res = res.wrapping_add(8);
        max = max.wrapping_sub(8);
    }

    while count > 1 {
        let c = *src.offset(res as isize);
        *dest.offset(res as isize) = c;
        if c == 0 {
            return res;
        }
        res = res.wrapping_add(1);
        count -= 1;
    }

    *dest.offset(res as isize) = 0;

    if *src.offset(res as isize) != 0 {
        -7
    } else {
        res
    }
}
