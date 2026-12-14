// SPDX-License-Identifier: GPL-2.0-only
//! Freestanding x86-64 guest PID 1. Linked only into the disposable initramfs.
#![no_std]
#![no_main]

use core::arch::{asm, global_asm};

// A Linux ELF entry point has no return address. Enter a normal SysV function.
global_asm!(".global _start", "_start:", "call guest_init", "ud2");

#[unsafe(no_mangle)]
extern "C" fn guest_init() -> ! {
    let pid: usize;
    // SAFETY: x86-64 getpid has no memory operands. syscall clobbers rcx/r11.
    unsafe { asm!("syscall", inlateout("rax") 39usize => pid, out("rcx") _, out("r11") _) };
    if pid == 1 {
        let msg = b"FOUNDRY: userspace pid=1 PASS\n";
        // SAFETY: write reads exactly the supplied immutable static byte range.
        unsafe {
            asm!("syscall", inlateout("rax") 1usize => _, in("rdi") 1usize,
                 in("rsi") msg.as_ptr(), in("rdx") msg.len(), out("rcx") _, out("r11") _);
        }
        // SAFETY: restart this guest. No fourth argument for RESTART.
        unsafe {
            asm!("syscall", inlateout("rax") 169usize => _, in("rdi") 0xfee1deadusize,
                 in("rsi") 672274793usize, in("rdx") 0x01234567usize, in("r10") 0usize,
                 out("rcx") _, out("r11") _);
        }
    }
    loop {
        core::hint::spin_loop()
    }
}

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    loop {
        core::hint::spin_loop()
    }
}
