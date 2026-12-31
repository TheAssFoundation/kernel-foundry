// SPDX-License-Identifier: GPL-2.0-only
// Written to try the test, not to ship: stac/clac and the `rep` alternatives are left out.
use core::arch::asm;
use core::ptr::addr_of_mut;

extern "C" {
    static mut current_task: *mut u8;
    static mut boot_cpu_data: [u8; 376];
    static mut __preempt_count: u64;
    static mut __fpu_state_size_dynamic: i32;
    static mut fpu_fpregs_owner_ctx: *mut u8;
    fn __local_bh_enable_ip(ip: u64, cnt: u32);
    fn restore_fpregs_from_fpstate(fpstate: *mut u8, mask: u64);
    fn __get_user_nocheck_8();
    fn __put_user_nocheck_4();
    fn __put_user_nocheck_8();
}

const FPU: usize = 0x800;
const FPU_FPSTATE: usize = 0x810;
const HEADER: usize = 512;
const SW_RESERVED: usize = 464;

unsafe fn current() -> *mut u8 {
    addr_of_mut!(current_task).read_volatile()
}
unsafe fn use_xsave() -> bool {
    (addr_of_mut!(boot_cpu_data) as *mut u8).add(0x43).read_volatile() & 4 != 0
}
unsafe fn clear_user(mut to: *mut u8, n: u64) -> u64 {
    let mut left = n;
    asm!("2: rep stosb", "3:",
        ".pushsection __ex_table,\"a\"", ".balign 4", ".long 2b - .", ".long 3b - .", ".long 3", ".popsection",
        inout("rcx") left, inout("rdi") to, in("rax") 0u64, options(nostack));
    let _ = to;
    left
}
unsafe fn copy_to_user(mut to: *mut u8, mut from: *const u8, n: u64) -> u64 {
    let mut left = n;
    asm!("2: rep movsb", "3:",
        ".pushsection __ex_table,\"a\"", ".balign 4", ".long 2b - .", ".long 3b - .", ".long 3", ".popsection",
        inout("rcx") left, inout("rdi") to, inout("rsi") from, options(nostack));
    let _ = (to, from);
    left
}
unsafe fn get_user_8(p: *mut u8) -> (i32, u64) {
    let (e, v): (u64, u64);
    asm!("call {f}", f = sym __get_user_nocheck_8, inout("rax") p as u64 => e, out("rdx") v);
    (e as i32, v)
}
unsafe fn put_user_8(p: *mut u8, v: u64) -> i32 {
    let e: u64;
    asm!("call {f}", f = sym __put_user_nocheck_8, inout("rcx") p as u64 => e, inout("rax") v => _);
    e as i32
}
unsafe fn put_user_4(p: *mut u8, v: u32) -> i32 {
    let e: u64;
    asm!("call {f}", f = sym __put_user_nocheck_4, inout("rcx") p as u64 => e, inout("eax") v => _);
    e as i32
}
unsafe fn access_ok(p: *mut u8, size: u64) -> bool {
    let user_max: u64;
    asm!("movabs {r}, 0x0123456789abcdef", "2:", ".pushsection runtime_ptr_USER_PTR_MAX,\"a\"", ".long 2b - 8 - .", ".popsection", r = out(reg) user_max);
    let sum = (p as u64).wrapping_add(size);
    sum <= user_max && sum >= p as u64
}
unsafe fn restore_userregs() {
    let task = current();
    if (task.add(0x2c) as *mut u32).read() & 0x0020_4000 != 0 {
        return;
    }
    let fpu = task.add(FPU);
    if !(fpu == addr_of_mut!(fpu_fpregs_owner_ctx).read_volatile() && (fpu as *mut u32).read() == 0) {
        restore_fpregs_from_fpstate((task.add(FPU_FPSTATE) as *mut *mut u8).read(), 0xe1cff);
        addr_of_mut!(fpu_fpregs_owner_ctx).write_volatile(fpu);
        (fpu as *mut u32).write(0);
    }
    asm!("lock and byte ptr [{t} + 2], 0xf7", t = in(reg) task);
}
unsafe fn fpregs_to_sigframe(buf: *mut u8) -> i32 {
    let mut err: i32;
    if use_xsave() {
        let fpstate = (current().add(FPU_FPSTATE) as *mut *mut u8).read();
        let mut mask = (fpstate.add(0x10) as *mut u64).read();
        if addr_of_mut!(__fpu_state_size_dynamic).read_volatile() > 0 {
            let (lo, hi): (u32, u32);
            asm!("xgetbv", in("ecx") 1u32, out("eax") lo, out("edx") hi);
            mask &= (lo as u64 | (hi as u64) << 32) | 0x802ff;
        }
        asm!("2: xsave64 [{b}]", "xor eax, eax", "3:",
            ".pushsection __ex_table,\"a\"", ".balign 4", ".long 2b - .", ".long 3b - .", ".long 15", ".popsection",
            b = in(reg) buf, inout("eax") mask as u32 => err, in("edx") (mask >> 32) as u32);
        return err;
    }
    asm!("2: fxsave64 [{b}]", "3:",
        ".pushsection __ex_table,\"a\"", ".balign 4", ".long 2b - .", ".long 3b - .", ".long 15", ".popsection",
        b = in(reg) buf, inout("eax") 0 => err);
    err
}
unsafe fn epilog(buf: *mut u8, fpstate: *mut u8) -> bool {
    let user_size = (fpstate.add(4) as *mut u32).read();
    let mut sw = [0u32; 12];
    sw[0] = 0x4650_5853;
    sw[1] = user_size.wrapping_add(4);
    let xf = (fpstate.add(0x10) as *mut u64).read();
    sw[2] = xf as u32;
    sw[3] = (xf >> 32) as u32;
    sw[4] = user_size;
    let mut err = copy_to_user(buf.add(SW_RESERVED), sw.as_ptr() as *const u8, 48) as i32;
    if !use_xsave() {
        return err == 0;
    }
    err |= put_user_4(buf.wrapping_add((fpstate.add(4) as *mut u32).read() as usize), 0x4650_5845);
    let (e, xfeatures) = get_user_8(buf.add(HEADER));
    let e2 = put_user_8(buf.add(HEADER), xfeatures | 3);
    err |= e | e2;
    err == 0
}

#[no_mangle]
pub unsafe extern "C" fn copy_fpstate_to_sigframe(buf: *mut u8, buf_fx: *mut u8, size: i32, pkru: u32) -> bool {
    let (buf, buf_fx) = (buf as *mut u8, buf_fx as *mut u8);
    let tsk = current();
    let fpstate = (tsk.add(FPU_FPSTATE) as *mut *mut u8).read();
    let _ = pkru;
    if !access_ok(buf, size as i64 as u64) {
        return false;
    }
    if use_xsave() && clear_user(buf_fx.add(HEADER), 64) != 0 {
        return false;
    }
    loop {
        asm!("add qword ptr [{p}], 0x200", p = in(reg) addr_of_mut!(__preempt_count));
        if (tsk as *mut u64).read_volatile() & (1 << 19) != 0 {
            restore_userregs();
        }
        let p = current().add(0x6ec) as *mut u32;
        p.write_volatile(p.read_volatile().wrapping_add(1));
        let ret = fpregs_to_sigframe(buf_fx);
        let p = current().add(0x6ec) as *mut u32;
        p.write_volatile(p.read_volatile().wrapping_sub(1));
        __local_bh_enable_ip(copy_fpstate_to_sigframe as usize as u64, 0x200);
        if ret == 0 {
            break;
        }
        if clear_user(buf_fx, (fpstate.add(4) as *mut u32).read() as u64) != 0 {
            return false;
        }
    }
    epilog(buf_fx, fpstate)
}
