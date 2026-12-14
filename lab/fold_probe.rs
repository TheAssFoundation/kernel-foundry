// SPDX-License-Identifier: GPL-2.0-only
//! Test-only FFI to Linux. The replacement sees only safe Rust slice calls.
use std::hint::black_box;

#[cfg(crc16)]
type Word = u16;
#[cfg(crc7)]
type Word = u8;
#[cfg(crc7)]
use borrowed::crc7_be as replacement;
#[cfg(crc16)]
use borrowed::crc16 as replacement;

unsafe extern "C" {
    #[cfg_attr(crc16, link_name = "crc16")]
    #[cfg_attr(crc7, link_name = "crc7_be")]
    fn linux_crc(state: Word, p: *const u8, len: usize) -> Word;
    fn clock_gettime(clock: i32, ts: *mut [i64; 2]) -> i32;
}

#[inline(always)]
fn original(state: Word, bytes: &[u8]) -> Word {
    // SAFETY: the pinned C routine only reads len live bytes and retains
    // nothing. An empty slice is not dereferenced, including its sentinel.
    unsafe { linux_crc(state, bytes.as_ptr(), bytes.len()) }
}

fn now() -> i64 {
    let mut ts = [0i64; 2];
    // SAFETY: Linux x86-64 timespec has two consecutive 64-bit longs.
    assert_eq!(unsafe { clock_gettime(3, &mut ts) }, 0);
    ts[0] * 1_000_000_000 + ts[1]
}

// Polynomial, one bit at a time. Independent of both tables.
fn oracle(mut s: Word, data: &[u8]) -> Word {
    for &b in data {
        s ^= b as Word;
        for _ in 0..8 {
            #[cfg(crc16)]
            {
                s = (s >> 1) ^ if s & 1 != 0 { 0xa001 } else { 0 };
            }
            #[cfg(crc7)]
            {
                s = (s << 1) ^ if s & 0x80 != 0 { 0x12 } else { 0 };
            }
        }
    }
    s
}

fn check(s: Word, bytes: &[u8]) {
    let expected = oracle(s, bytes);
    assert_eq!(original(s, bytes), expected);
    assert_eq!(replacement(s, bytes), expected);
}

#[inline(never)]
fn measure<const RUST: bool>(inputs: &[(Word, &[u8])]) -> (i64, u64) {
    let mut sum = 0;
    let start = now();
    for &(state, data) in inputs {
        let value = if RUST {
            replacement(state, data)
        } else {
            original(state, data)
        };
        sum += u64::from(value);
    }
    black_box(sum);
    (now() - start, sum)
}

fn main() {
    for s in 0..=Word::MAX {
        check(s, &[]);
        for b in 0..=u8::MAX {
            check(s, &[b]);
        }
    }
    let mut x = 0x84174b9ac3beb250u64;
    let mut next = || {
        x ^= x >> 12;
        x ^= x << 25;
        x ^= x >> 27;
        x.wrapping_mul(2685821657736338717)
    };
    let data = std::array::from_fn::<_, 4160, _>(|_| next() as u8);
    for i in 0..65536 {
        let offset = i % 64;
        let len = if i <= 4096 { i } else { next() as usize % 257 };
        let bytes = &data[offset..offset + len];
        let s = next() as Word;
        check(s, bytes);
        let (prefix, suffix) = bytes.split_at(next() as usize % (len + 1));
        assert_eq!(
            replacement(replacement(s, prefix), suffix),
            original(s, bytes)
        );
    }
    println!("{}", (Word::MAX as u64 + 1) * 257 + 65536);
    for (calls, min, span) in [(32768, 1, 32), (512, 1024, 3073)] {
        let mut inputs = vec![];
        for i in 0..calls {
            let len = min + next() as usize % span;
            let start = i % 64;
            inputs.push((next() as Word, &data[start..start + len]));
        }
        for i in 0..23 {
            let mut results = [(0, 0); 2];
            for j in 0..2 {
                let side = (i + j) % 2;
                results[side] = if side == 0 {
                    measure::<false>(black_box(&inputs))
                } else {
                    measure::<true>(black_box(&inputs))
                };
            }
            assert_eq!(results[0].1, results[1].1);
            if i >= 2 {
                println!("{} {}", results[0].0, results[1].0);
            }
        }
    }
}
