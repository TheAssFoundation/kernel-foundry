// SPDX-License-Identifier: GPL-2.0-only
/* A-REAL1: the first program of the lab kernel's guest. No C library: every line is one system call, so the kernel
   functions it reaches are known by what stands here. It ends with reboot(), which ends the virtual machine.
   Build: gcc -O1 -static -nostdlib -ffreestanding -fno-stack-protector -o init init.c
   Written with AI assistance (Claude). */
typedef unsigned long u;
static long sc(long n, u a, u b, u c, u d, u e, u f) {
    long r; register u r10 __asm__("r10") = d; register u r8 __asm__("r8") = e; register u r9 __asm__("r9") = f;
    __asm__ volatile("syscall" : "=a"(r) : "a"(n), "D"(a), "S"(b), "d"(c), "r"(r10), "r"(r8), "r"(r9) : "rcx", "r11", "memory");
    return r;
}
#define S(n, ...) sc(n, __VA_ARGS__)
static u len(const char *s) { u n = 0; while (s[n]) n++; return n; }
static void say(const char *s) { S(1, 1, (u)s, len(s), 0, 0, 0); }
static void on_signal(int n) { (void)n; }
static void restorer(void) { S(15, 0, 0, 0, 0, 0, 0); }
struct ksigaction { void (*handler)(int); u flags; void (*restorer)(void); u mask; };
static char buf[8192];

void _start(void) {
    __asm__ volatile("and $-16, %rsp");
    S(2, (u)"/dev/console", 2, 0, 0, 0, 0); S(32, 0, 0, 0, 0, 0, 0); S(32, 0, 0, 0, 0, 0, 0);          /* open x1, dup x2: 0, 1, 2 */
    say("anvil-real: start\n");
    /* files on the root file system (memory) */
    S(83, (u)"/t", 0755, 0, 0, 0, 0); S(80, (u)"/t", 0, 0, 0, 0, 0);                                   /* mkdir, chdir */
    long fd = S(2, (u)"/t/a", 0102 | 01000, 0644, 0, 0, 0);                                            /* open O_CREAT|O_RDWR|O_TRUNC */
    for (int i = 0; i < 40; i++) S(1, fd, (u)buf, sizeof buf, 0, 0, 0);                                /* write 320 KiB */
    S(8, fd, 0, 0, 0, 0, 0); S(0, fd, (u)buf, sizeof buf, 0, 0, 0); S(17, fd, (u)buf, 100, 4096, 0, 0); /* lseek, read, pread */
    S(5, fd, (u)buf, 0, 0, 0, 0); S(77, fd, 1000, 0, 0, 0, 0); S(74, fd, 0, 0, 0, 0, 0);               /* fstat, ftruncate, fsync */
    S(72, fd, 1, 0, 0, 0, 0); S(72, fd, 3, 0, 0, 0, 0); S(16, fd, 0x5401, (u)buf, 0, 0, 0);            /* fcntl, ioctl(TCGETS) on a file */
    u map = S(9, 0, 1 << 20, 3, 1, fd, 0); S(26, map, 4096, 4, 0, 0, 0); S(11, map, 1 << 20, 0, 0, 0, 0); /* mmap file, msync, munmap */
    S(3, fd, 0, 0, 0, 0, 0);
    S(82, (u)"/t/a", (u)"/t/b", 0, 0, 0, 0); S(86, (u)"/t/b", (u)"/t/c", 0, 0, 0, 0); S(88, (u)"/t/b", (u)"/t/s", 0, 0, 0, 0); /* rename, link, symlink */
    S(89, (u)"/t/s", (u)buf, 100, 0, 0, 0); S(4, (u)"/t/c", (u)buf, 0, 0, 0, 0); S(6, (u)"/t/s", (u)buf, 0, 0, 0, 0); /* readlink, stat, lstat */
    S(90, (u)"/t/c", 0600, 0, 0, 0, 0); S(92, (u)"/t/c", 1, 1, 0, 0, 0); S(21, (u)"/t/c", 4, 0, 0, 0, 0); /* chmod, chown, access */
    long d = S(2, (u)"/t", 0200000, 0, 0, 0, 0); S(217, d, (u)buf, sizeof buf, 0, 0, 0); S(3, d, 0, 0, 0, 0, 0); /* getdents64 */
    S(79, (u)buf, sizeof buf, 0, 0, 0, 0); S(137, (u)"/t", (u)buf, 0, 0, 0, 0);                        /* getcwd, statfs */
    S(87, (u)"/t/c", 0, 0, 0, 0, 0); S(87, (u)"/t/s", 0, 0, 0, 0, 0); S(87, (u)"/t/b", 0, 0, 0, 0, 0);  /* unlink */
    /* memory */
    u m = S(9, 0, 4 << 20, 3, 0x22, -1, 0); for (u i = 0; i < (4u << 20); i += 4096) ((char *)m)[i] = 1; /* mmap anonymous, touch */
    S(10, m, 1 << 20, 1, 0, 0, 0); S(28, m, 1 << 20, 4, 0, 0, 0); S(149, m, 1 << 16, 0, 0, 0, 0); S(150, m, 1 << 16, 0, 0, 0, 0); /* mprotect, madvise, mlock, munlock */
    S(25, m, 1 << 20, 2 << 20, 1, 0, 0); S(11, m, 4 << 20, 0, 0, 0, 0); u b = S(12, 0, 0, 0, 0, 0, 0); S(12, b + 65536, 0, 0, 0, 0, 0); /* mremap, munmap, brk */
    /* processes, signals, pipes */
    int p[2]; S(22, (u)p, 0, 0, 0, 0, 0);
    struct ksigaction sa = { on_signal, 0x04000000, restorer, 0 }; S(13, 10, (u)&sa, 0, 8, 0, 0);       /* rt_sigaction(SIGUSR1) */
    long pid = S(57, 0, 0, 0, 0, 0, 0);                                                                 /* fork */
    if (pid == 0) { S(1, p[1], (u)"child\n", 6, 0, 0, 0); S(62, S(110, 0, 0, 0, 0, 0, 0), 10, 0, 0, 0, 0); S(60, 3, 0, 0, 0, 0, 0); }
    S(0, p[0], (u)buf, 6, 0, 0, 0); int st; S(61, pid, (u)&st, 0, 0, 0, 0);                            /* read pipe, wait4 */
    u ts[2] = { 0, 20000000 }; S(35, (u)ts, 0, 0, 0, 0, 0); S(228, 1, (u)ts, 0, 0, 0, 0); S(96, (u)ts, 0, 0, 0, 0, 0); /* nanosleep, clock_gettime, gettimeofday */
    struct { int fd; short ev, rev; } pf = { p[0], 1, 0 }; S(7, (u)&pf, 1, 10, 0, 0, 0);               /* poll */
    S(39, 0, 0, 0, 0, 0, 0); S(102, 0, 0, 0, 0, 0, 0); S(63, (u)buf, 0, 0, 0, 0, 0); S(99, (u)buf, 0, 0, 0, 0, 0); /* getpid, getuid, uname, sysinfo */
    S(97, 7, (u)buf, 0, 0, 0, 0); S(160, 7, (u)buf, 0, 0, 0, 0); S(100, (u)buf, 0, 0, 0, 0, 0); S(98, 0, (u)buf, 0, 0, 0, 0); /* getrlimit, setrlimit, times, getrusage */
    S(24, 0, 0, 0, 0, 0, 0); S(141, 0, 0, 5, 0, 0, 0); S(140, 0, 0, 0, 0, 0, 0); S(157, 15, (u)"anvil", 0, 0, 0, 0); S(157, 16, (u)buf, 0, 0, 0, 0); /* sched_yield, setpriority, getpriority, prctl */
    S(95, 022, 0, 0, 0, 0, 0); S(112, 0, 0, 0, 0, 0, 0); S(109, 0, 0, 0, 0, 0, 0); S(14, 0, 0, (u)buf, 8, 0, 0); /* umask, setsid, setpgid, rt_sigprocmask */
    S(202, (u)buf, 1, 0, (u)ts, 0, 0); S(16, 1, 0x5401, (u)buf, 0, 0, 0); S(16, 1, 0x5413, (u)buf, 0, 0, 0); /* futex wait (times out), TCGETS, TIOCGWINSZ */
    S(318, (u)buf, 16, 0, 0, 0, 0); S(3, p[0], 0, 0, 0, 0, 0); S(3, p[1], 0, 0, 0, 0, 0);               /* getrandom */
    S(165, (u)"none", (u)"/t", (u)"tmpfs", 0, 0, 0); S(165, (u)"none", (u)"/t", (u)"proc", 0, 0, 0); S(166, (u)"/t", 0, 0, 0, 0, 0); /* mount (may fail), umount */
    S(162, 0, 0, 0, 0, 0, 0);                                                                           /* sync */
    say("anvil-real: done\n");
    S(169, 0xfee1dead, 672274793, 0x01234567, 0, 0, 0);                                                 /* reboot: restart, the VM then exits */
    for (;;) S(60, 0, 0, 0, 0, 0, 0);
}
