// Pilot contract for the MIT Lincoln Laboratory TRACTOR TU and Zstandard cases.
// See MIT-LICENSE and ZSTD-LICENSE. One freshly initialized VM per arm per process.
#[repr(C)]
struct List {
    data: *mut i32,
    len: usize,
    cap: usize,
}
#[repr(C)]
struct Vm {
    stack: List,
    trace: List,
    steps: i32,
}
unsafe extern "C" {
    fn iv_push(v: *mut List, x: i32) -> bool;
    fn malloc(n: usize) -> *mut std::ffi::c_void;
}
#[derive(Default)]
struct Machine {
    kind: i32,
    a: i32,
    flip: bool,
    stack: Vec<i32>,
    trace: Vec<i32>,
    steps: i32,
}
impl Machine {
    fn target(&mut self, x: i32) -> i32 {
        match self.kind {
            0 => {
                if x < 0 {
                    return 5 + (self.a & 1);
                }
                self.a ^= x << 1;
                [0, 2, 4, 1, 3, 5, 5, 7][(((x >> 2) ^ self.a) & 7) as usize]
            }
            1 => {
                self.flip = !self.flip;
                if x < 0 {
                    return if self.flip { 2 } else { 6 };
                }
                [4, 3, 3, 1, 0, 5, 7, 4][((x ^ if self.flip { 127 } else { 31 }) & 7) as usize]
            }
            _ => {
                if x < 0 {
                    7
                } else {
                    [0, 1, 1, 1, 2, 2, 2, 3, 4, 4][(x % 10) as usize]
                }
            }
        }
    }
    fn classify(&mut self, x: i32) -> i32 {
        match self.kind {
            0 => {
                let a = self.target(x);
                let b = self.target(a - 5);
                let c = self.target(b ^ 3);
                let d = self.target((b ^ 85) + 7);
                a ^ (b << 1) ^ (c << 2) ^ (d << 3)
            }
            1 => {
                let x = x.wrapping_add(1);
                let a = self.target(x);
                let b = self.target(a + 9);
                let c = self.target(((a + 9) ^ 0x2222) - 17);
                let d = self.target(c ^ x);
                (a << 1) ^ (b << 2) ^ (c << 3) ^ (d << 4)
            }
            _ => {
                let a = self.target(x.wrapping_add(1));
                self.target(a)
            }
        }
    }
    fn stream(&mut self, xs: &[i32]) -> i32 {
        let mut acc: i32 = if self.kind == 1 { 1 } else { 0 };
        for &x in xs {
            match self.kind {
                0 => {
                    for j in 0..3 {
                        let t = self.target(x.wrapping_add(j));
                        if t & 1 == 0 {
                            acc = acc.wrapping_add(t)
                        } else {
                            acc ^= t << j;
                            if t == 5 {
                                break;
                            }
                        }
                    }
                }
                1 => {
                    for j in 1..=4 {
                        match self.target(x.wrapping_sub(j)) {
                            6 => {
                                acc = acc.wrapping_sub(6);
                                break;
                            }
                            3 => (),
                            t => acc = acc.wrapping_mul(3) ^ t,
                        }
                    }
                }
                _ => {
                    let t = self.target(x);
                    if t & 1 == 0 {
                        acc += t * 2
                    } else {
                        acc ^= t + 7
                    }
                }
            }
        }
        // C compares clamped size_t against a negative long long converted to unsigned.
        if self.kind == 0 { i32::MIN } else { acc }
    }
    fn run(&mut self, mut code: &[i32]) -> Result<(), i32> {
        fn next(code: &mut &[i32], err: i32) -> Result<i32, i32> {
            let (&x, rest) = code.split_first().ok_or(err)?;
            *code = rest;
            Ok(x)
        }
        while !code.is_empty() {
            let op = next(&mut code, 99)?;
            self.steps += 1;
            let top = self.stack.last().copied().unwrap_or(0);
            let event = match op {
                0 => {
                    self.stack.push(next(&mut code, 1)?);
                    0
                }
                1 | 2 => {
                    let b = self.stack.pop().ok_or(op + 1)?;
                    let a = self.stack.pop().ok_or(op + 1)?;
                    self.stack.push(if op == 1 {
                        a.wrapping_add(b)
                    } else {
                        a.wrapping_mul(b)
                    });
                    op
                }
                3 => {
                    self.stack.push(top);
                    3
                }
                4 => {
                    self.stack.pop().ok_or(4)?;
                    4
                }
                5 | 8 => {
                    let v = self.classify(top);
                    self.stack.push(v);
                    if op == 8 {
                        13
                    } else {
                        match v {
                            0..=2 => v + 5,
                            3 | 4 => 8,
                            _ => 9,
                        }
                    }
                }
                6 => {
                    let k = next(&mut code, 5)? as usize;
                    if self.stack.pop().ok_or(6)? != 0 {
                        code = code.get(k..).ok_or(7)?;
                        10
                    } else {
                        11
                    }
                }
                7 => {
                    let n = next(&mut code, 8)?;
                    let inner = next(&mut code, 9)?;
                    for _ in 0..n {
                        if self.run(&[inner]).is_err() {
                            self.trace.push(12);
                            break;
                        }
                    }
                    continue;
                }
                9 => {
                    let m = next(&mut code, 10)? as usize;
                    let start = self.stack.len().checked_sub(m).ok_or(11)?;
                    let mut xs = self.stack.split_off(start);
                    for v in xs.iter_mut().rev() {
                        if let Some(x) = self.stack.pop() {
                            *v = x
                        }
                    }
                    let value = self.stream(&xs);
                    self.stack.push(value);
                    14
                }
                10 => break,
                _ => return Err(99),
            };
            self.trace.push(event)
        }
        Ok(())
    }
}
// SAFETY: The corpus C driver supplies a valid nonempty program and fresh VM.
#[unsafe(no_mangle)]
unsafe extern "C" fn run_engine(kind: i32, p: *const i32, n: usize, out: &mut Vm) -> i32 {
    let mut vm = Machine {
        kind,
        ..Default::default()
    };
    let result = vm.run(unsafe { std::slice::from_raw_parts(p, n) });
    out.steps = vm.steps;
    for (items, dst) in [(vm.stack, &mut out.stack), (vm.trace, &mut out.trace)] {
        for x in items {
            if !unsafe { iv_push(dst, x) } {
                return 100;
            }
        }
    }
    result.err().unwrap_or(0)
}
fn offsets(buf: &[u8], count: usize) -> Option<Vec<usize>> {
    let mut pos = 0;
    let mut out = Vec::new();
    while out.len() < count && pos < buf.len() {
        out.push(pos);
        pos += buf[pos..]
            .iter()
            .position(|&b| b == 0)
            .map_or(buf.len() - pos, |n| n + 1);
    }
    (out.len() == count).then_some(out)
}
// SAFETY: The caller owns n initialized bytes and frees the returned pointer array.
#[unsafe(no_mangle)]
unsafe extern "C" fn UTIL_createLinePointers(
    p: *const u8,
    count: usize,
    n: usize,
) -> *mut *const u8 {
    let Some(v) = offsets(unsafe { std::slice::from_raw_parts(p, n) }, count) else {
        return std::ptr::null_mut();
    };
    let out = unsafe { malloc(std::mem::size_of_val(v.as_slice())) }.cast::<*const u8>();
    if !out.is_null() {
        for (i, x) in v.into_iter().enumerate() {
            unsafe { out.add(i).write(p.add(x)) }
        }
    }
    out
}
