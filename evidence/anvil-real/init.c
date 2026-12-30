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

/* The second part (30 Dec 2026): more of the kernel, so that more functions are called at all. Whatever the lab's kernel
   was built without simply returns an error. */
static void cat(const char *path) { long f = S(2, (u)path, 0, 0, 0, 0, 0); if (f >= 0) { S(0, f, (u)buf, sizeof buf, 0, 0, 0); S(0, f, (u)buf, sizeof buf, 0, 0, 0); S(3, f, 0, 0, 0, 0, 0); } }
static void list(const char *path) { long f = S(2, (u)path, 0200000, 0, 0, 0, 0); if (f >= 0) { S(217, f, (u)buf, sizeof buf, 0, 0, 0); S(3, f, 0, 0, 0, 0, 0); } }
static void more(void) {
    u ts[4] = { 0, 5000000, 0, 5000000 };
    u nap[2] = { 0, 20000000 };
    /* event files, timers */
    long ep = S(291, 0, 0, 0, 0, 0, 0), ev = S(290, 0, 0, 0, 0, 0, 0), tf = S(283, 1, 0, 0, 0, 0, 0);   /* epoll_create1, eventfd2, timerfd_create */
    struct { unsigned events; u data; } __attribute__((packed)) ee = { 1, 7 };
    S(233, ep, 1, ev, (u)&ee, 0, 0); S(233, ep, 1, tf, (u)&ee, 0, 0);                                   /* epoll_ctl add */
    u one = 1; S(1, ev, (u)&one, 8, 0, 0, 0); S(286, tf, 0, (u)ts, 0, 0, 0);                            /* eventfd write, timerfd_settime */
    S(232, ep, (u)buf, 4, 20, 0, 0); S(0, ev, (u)buf, 8, 0, 0, 0); S(232, ep, (u)buf, 4, 20, 0, 0); S(0, tf, (u)buf, 8, 0, 0, 0); /* epoll_wait, reads */
    S(233, ep, 2, ev, 0, 0, 0); S(3, ev, 0, 0, 0, 0, 0); S(3, tf, 0, 0, 0, 0, 0); S(3, ep, 0, 0, 0, 0, 0); /* epoll_ctl del, close */
    u mask = 1 << 9; long sf = S(289, -1, (u)&mask, 8, 0, 0, 0); S(3, sf, 0, 0, 0, 0, 0);               /* signalfd4 */
    long in = S(294, 0, 0, 0, 0, 0, 0); S(254, in, (u)"/t", 0x100, 0, 0, 0);                            /* inotify_init1, inotify_add_watch(IN_CREATE) */
    long f = S(2, (u)"/t/n", 0102, 0600, 0, 0, 0); S(0, in, (u)buf, 256, 0, 0, 0); S(3, in, 0, 0, 0, 0, 0); /* a create, read the event */
    struct ksigaction sa = { on_signal, 0x04000000, restorer, 0 }; S(13, 14, (u)&sa, 0, 8, 0, 0);       /* rt_sigaction(SIGALRM) */
    u it[4] = { 0, 0, 0, 3000 }; S(38, 0, (u)it, 0, 0, 0, 0); S(35, (u)nap, 0, 0, 0, 0, 0);                  /* setitimer 3 ms; the sleep is cut short by the signal */
    long tid = 0; S(222, 1, 0, (u)&tid, 0, 0, 0); S(223, tid, 0, (u)ts, 0, 0, 0); S(35, (u)nap, 0, 0, 0, 0, 0); S(226, tid, 0, 0, 0, 0, 0); /* timer_create, settime, sleep, delete */
    S(62, S(39, 0, 0, 0, 0, 0, 0), 14, 0, 0, 0, 0);                                                     /* kill(self, SIGALRM) */
    /* files, the second round */
    struct { u base, len; } iov[2] = { { (u)buf, 100 }, { (u)buf + 100, 100 } };
    S(20, f, (u)iov, 2, 0, 0, 0); S(8, f, 0, 0, 0, 0, 0); S(19, f, (u)iov, 2, 0, 0, 0);                 /* writev, lseek, readv */
    S(285, f, 0, 0, 1 << 16, 0, 0); S(73, f, 2, 0, 0, 0, 0); S(73, f, 8, 0, 0, 0, 0); S(91, f, 0640, 0, 0, 0, 0); /* fallocate, flock, fchmod */
    S(332, -100, (u)"/t/n", 0, 0x7ff, (u)buf, 0); S(280, -100, (u)"/t/n", 0, 0, 0, 0); S(76, (u)"/t/n", 10, 0, 0, 0, 0); /* statx, utimensat, truncate */
    int q[2]; S(293, (u)q, 0, 0, 0, 0, 0); S(8, f, 0, 0, 0, 0, 0); S(275, f, 0, q[1], 0, 10, 0); S(0, q[0], (u)buf, 10, 0, 0, 0); /* pipe2, splice */
    long g = S(2, (u)"/t/o", 0102, 0600, 0, 0, 0); u off = 0; S(40, g, f, (u)&off, 10, 0, 0);          /* sendfile */
    S(292, g, 9, 0, 0, 0, 0); S(3, 9, 0, 0, 0, 0, 0); S(3, g, 0, 0, 0, 0, 0); S(3, q[0], 0, 0, 0, 0, 0); S(3, q[1], 0, 0, 0, 0, 0); S(3, f, 0, 0, 0, 0, 0); /* dup3, close */
    long mf = S(319, (u)"m", 0, 0, 0, 0, 0); S(77, mf, 1 << 16, 0, 0, 0, 0);                            /* memfd_create, ftruncate */
    u mm = S(9, 0, 1 << 16, 3, 1, mf, 0); if ((long)mm > 0) { ((char *)mm)[0] = 1; S(27, mm, 1 << 16, (u)buf, 0, 0, 0); S(11, mm, 1 << 16, 0, 0, 0, 0); } S(3, mf, 0, 0, 0, 0, 0); /* mmap shared, mincore */
    S(133, (u)"/t/null", 020666, 0x103, 0, 0, 0); f = S(2, (u)"/t/null", 2, 0, 0, 0, 0); S(1, f, (u)buf, 100, 0, 0, 0); S(3, f, 0, 0, 0, 0, 0); /* mknod, /dev/null */
    S(133, (u)"/t/zero", 020666, 0x105, 0, 0, 0); cat("/t/zero"); S(133, (u)"/t/fifo", 010666, 0, 0, 0, 0); /* /dev/zero, a fifo */
    S(87, (u)"/t/n", 0, 0, 0, 0, 0); S(87, (u)"/t/o", 0, 0, 0, 0, 0); S(87, (u)"/t/null", 0, 0, 0, 0, 0); S(87, (u)"/t/zero", 0, 0, 0, 0, 0); S(87, (u)"/t/fifo", 0, 0, 0, 0, 0);
    /* the terminal */
    S(16, 1, 0x5401, (u)buf, 0, 0, 0); S(16, 1, 0x5402, (u)buf, 0, 0, 0); S(16, 1, 0x5403, (u)buf, 0, 0, 0); /* TCGETS, TCSETS, TCSETSW */
    S(16, 1, 0x540B, 2, 0, 0, 0); S(16, 1, 0x541B, (u)buf, 0, 0, 0); S(16, 1, 0x540F, (u)buf, 0, 0, 0); S(16, 1, 0x5414, (u)buf, 0, 0, 0); /* TCFLSH, FIONREAD, TIOCGPGRP, TIOCSWINSZ */
    say("anvil-real: \033[1mterminal\033[0m\r\n\t\b.\n");
    /* scheduler */
    int prio = 1; S(144, 0, 1, (u)&prio, 0, 0, 0); S(24, 0, 0, 0, 0, 0, 0); S(145, 0, 0, 0, 0, 0, 0); prio = 0; S(144, 0, 0, (u)&prio, 0, 0, 0); /* sched_setscheduler FIFO, yield, getscheduler, back */
    S(144, 0, 3, (u)&prio, 0, 0, 0); S(144, 0, 5, (u)&prio, 0, 0, 0); S(144, 0, 0, (u)&prio, 0, 0, 0);  /* batch, idle, normal */
    u cpus = 1; S(203, 0, 8, (u)&cpus, 0, 0, 0); S(204, 0, 8, (u)buf, 0, 0, 0); S(148, 0, (u)ts, 0, 0, 0, 0); /* sched_setaffinity, getaffinity, rr_get_interval */
    S(141, 0, 0, 10, 0, 0, 0); S(251, 1, 0, 0x4000, 0, 0, 0);                                            /* setpriority, ioprio_set */
    long pid = S(57, 0, 0, 0, 0, 0, 0);                                                                 /* a child that spins and is stopped, continued, killed */
    if (pid == 0) { for (;;) S(24, 0, 0, 0, 0, 0, 0); }
    S(35, (u)ts, 0, 0, 0, 0, 0); S(62, pid, 19, 0, 0, 0, 0); S(35, (u)ts, 0, 0, 0, 0, 0); S(62, pid, 18, 0, 0, 0, 0); S(62, pid, 9, 0, 0, 0, 0); int st; S(61, pid, (u)&st, 0, 0, 0, 0);
    /* file systems, mounts */
    S(83, (u)"/p", 0755, 0, 0, 0, 0); S(83, (u)"/s", 0755, 0, 0, 0, 0); S(83, (u)"/d", 0755, 0, 0, 0, 0); S(83, (u)"/m", 0755, 0, 0, 0, 0); S(83, (u)"/m2", 0755, 0, 0, 0, 0);
    S(165, (u)"proc", (u)"/p", (u)"proc", 0, 0, 0); S(165, (u)"sysfs", (u)"/s", (u)"sysfs", 0, 0, 0); S(165, (u)"dev", (u)"/d", (u)"devtmpfs", 0, 0, 0);
    cat("/p/meminfo"); cat("/p/cpuinfo"); cat("/p/interrupts"); cat("/p/stat"); cat("/p/self/maps"); cat("/p/self/status"); cat("/p/self/stat"); cat("/p/mounts");
    cat("/p/uptime"); cat("/p/loadavg"); cat("/p/version"); cat("/p/filesystems"); cat("/p/devices"); cat("/p/consoles"); cat("/p/vmstat"); cat("/p/zoneinfo");
    cat("/p/slabinfo"); cat("/p/iomem"); cat("/p/ioports"); cat("/p/cmdline"); cat("/p/buddyinfo"); cat("/p/pagetypeinfo"); cat("/p/vmallocinfo"); cat("/p/timer_list");
    cat("/p/sched_debug"); cat("/p/schedstat"); cat("/p/softirqs"); cat("/p/kallsyms"); cat("/p/self/mountinfo"); cat("/p/self/smaps"); cat("/p/tty/drivers"); cat("/p/sys/kernel/ostype");
    list("/p"); list("/p/self"); list("/p/self/fd"); list("/p/sys/kernel"); list("/s"); list("/s/devices"); list("/s/devices/system"); list("/s/class"); list("/s/bus"); list("/s/kernel"); list("/d");
    cat("/s/devices/system/cpu/online"); cat("/s/kernel/uevent_seqnum"); cat("/s/class/tty/console/dev"); cat("/s/class/tty/ttyS0/uevent"); cat("/s/class/input/mice/uevent"); cat("/s/bus/serio/drivers_autoprobe");
    f = S(2, (u)"/d/ttyS0", 2 | 0400 | 04000, 0, 0, 0, 0); if (f >= 0) { S(16, f, 0x5401, (u)buf, 0, 0, 0); S(16, f, 0x5415, (u)buf, 0, 0, 0); S(1, f, (u)"\n", 1, 0, 0, 0); S(3, f, 0, 0, 0, 0, 0); } /* a serial port: TCGETS, TIOCMGET */
    f = S(2, (u)"/d/tty0", 2 | 0400, 0, 0, 0, 0); if (f >= 0) { S(1, f, (u)"\033[2J\033[1;1Hvt\n", 13, 0, 0, 0); S(16, f, 0x4B3A, 0, 0, 0, 0); S(16, f, 0x5603, (u)buf, 0, 0, 0); S(3, f, 0, 0, 0, 0, 0); } /* the virtual terminal */
    cat("/d/urandom"); cat("/d/kmsg"); f = S(2, (u)"/d/input/mice", 0 | 04000, 0, 0, 0, 0); if (f >= 0) { S(0, f, (u)buf, 16, 0, 0, 0); S(3, f, 0, 0, 0, 0, 0); }
    S(165, (u)"none", (u)"/m", (u)"tmpfs", 0, 0, 0); f = S(2, (u)"/m/x", 0102, 0600, 0, 0, 0); S(1, f, (u)buf, 4096, 0, 0, 0); S(3, f, 0, 0, 0, 0, 0);
    S(165, (u)"/m", (u)"/m2", 0, 4096, 0, 0); S(165, 0, (u)"/m2", 0, 32 | 1, 0, 0); S(165, 0, (u)"/m", 0, 1 << 18, 0, 0); /* bind, remount read-only, make private */
    long ot = S(428, -100, (u)"/m", 1, 0, 0, 0); S(3, ot, 0, 0, 0, 0, 0);                              /* open_tree(OPEN_TREE_CLONE) */
    u attr[4] = { 1, 0, 0, 0 }; S(442, -100, (u)"/m2", 0, (u)attr, 32, 0);                              /* mount_setattr */
    long fs = S(430, (u)"tmpfs", 0, 0, 0, 0, 0); S(431, fs, 6, 0, 0, 0, 0); long fm = S(432, fs, 0, 0, 0, 0, 0); S(429, fm, (u)"", -100, (u)"/t", 4, 0); /* fsopen, fsconfig create, fsmount, move_mount */
    S(3, fs, 0, 0, 0, 0, 0); S(3, fm, 0, 0, 0, 0, 0); S(137, (u)"/m", (u)buf, 0, 0, 0, 0); S(166, (u)"/t", 2, 0, 0, 0, 0); S(166, (u)"/m2", 0, 0, 0, 0, 0); S(166, (u)"/m", 2, 0, 0, 0, 0); /* statfs, umount2 */
    pid = S(57, 0, 0, 0, 0, 0, 0);                                                                      /* a child in a mount namespace of its own, with a new root */
    if (pid == 0) { S(272, 0x20000, 0, 0, 0, 0, 0); S(165, (u)"none", (u)"/m", (u)"tmpfs", 0, 0, 0); S(161, (u)"/m", 0, 0, 0, 0, 0); S(80, (u)"/", 0, 0, 0, 0, 0); S(60, 0, 0, 0, 0, 0, 0); }
    S(61, pid, (u)&st, 0, 0, 0, 0);
    S(166, (u)"/d", 0, 0, 0, 0, 0); S(166, (u)"/s", 0, 0, 0, 0, 0); S(166, (u)"/p", 0, 0, 0, 0, 0);
    /* the rest */
    S(103, 10, 0, 0, 0, 0, 0); S(103, 3, (u)buf, sizeof buf, 0, 0, 0); S(170, (u)"lab", 3, 0, 0, 0, 0); S(135, 0xffffffff, 0, 0, 0, 0, 0); /* syslog size, read all, sethostname, personality */
    u pe[16] = { 1 | (u)128 << 32, 0, 0, 0, 0, 1 }; long pf = S(298, (u)pe, 0, -1, -1, 0, 0);          /* perf_event_open: software, cpu clock, disabled */
    if (pf >= 0) { S(16, pf, 0x2400, 0, 0, 0, 0); S(0, pf, (u)buf, 8, 0, 0, 0); S(16, pf, 0x2401, 0, 0, 0, 0); S(3, pf, 0, 0, 0, 0, 0); }
    u big = S(9, 0, 64 << 20, 3, 0x22, -1, 0); if ((long)big > 0) { for (u i = 0; i < (64u << 20); i += 4096) ((char *)big)[i] = 1; S(28, big, 64 << 20, 4, 0, 0, 0); S(28, big, 64 << 20, 8, 0, 0, 0); S(11, big, 64 << 20, 0, 0, 0, 0); } /* 64 MiB touched, MADV_DONTNEED, MADV_FREE */
    S(151, 1, 0, 0, 0, 0, 0); S(152, 0, 0, 0, 0, 0, 0);                                                 /* mlockall, munlockall */
}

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
    more();
    say("anvil-real: done\n");
    S(169, 0xfee1dead, 672274793, 0x01234567, 0, 0, 0);                                                 /* reboot: restart, the VM then exits */
    for (;;) S(60, 0, 0, 0, 0, 0, 0);
}
