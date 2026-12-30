#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""A-REAL1: boot the lab kernel in a virtual machine and see which functions are really called, with what arguments.

The kernel is the corpus's own configuration, unchanged: nothing is patched in. The virtual machine's debugger port
(QEMU's gdb stub, over a socket file) sets a breakpoint on the first instruction of every wanted function. At each stop
the registers that carry the arguments are read, and with --objects the bytes behind pointer arguments; the breakpoint is
then taken out, so every function is recorded on its first call (--calls N: on its first N calls).

    record.py --kernel bzImage --vmlinux vmlinux --map System.map --init INIT_BINARY --names FILE --out OUT.json [--after rest_init] [--calls N] [--objects BYTES]
FILE holds one function name per line. Runs in the sandbox with KVM (ram_scope vm); needs no network.
Written with AI assistance (Claude)."""
import argparse, json, os, socket, struct, subprocess, sys, tempfile, time
from pathlib import Path

REGS = ('rax', 'rbx', 'rcx', 'rdx', 'rsi', 'rdi', 'rbp', 'rsp', 'r8', 'r9', 'r10', 'r11', 'r12', 'r13', 'r14', 'r15', 'rip')
ARGS = ('rdi', 'rsi', 'rdx', 'rcx', 'r8', 'r9')


def cpio(files):
    """A `newc` archive of {path: (mode, bytes)}: what the kernel unpacks as its first file system."""
    out, ino = b'', 1
    for name, (mode, data) in list(files.items()) + [('TRAILER!!!', (0, b''))]:
        n = name.encode() + b'\0'
        head = b'070701' + b''.join(b'%08X' % v for v in (ino, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(n), 0))
        out += head + n
        out += b'\0' * (-len(out) % 4) + data
        out += b'\0' * (-len(out) % 4)
        ino += 1
    return out + b'\0' * (-len(out) % 512)


def rewritten(vmlinux):
    """Addresses of instructions the running kernel rewrites (jump labels, static calls). A breakpoint is one byte put
    over an instruction; when the kernel then rewrites that instruction and the breakpoint is taken out later, the old
    byte goes back into the new instruction. The first program of the guest died of it (boot-all-2). Functions that
    begin with such an instruction are left out."""
    out = set()
    try:
        secs = subprocess.run(['readelf', '-SW', vmlinux], capture_output=True, text=True).stdout
        data = Path(vmlinux).read_bytes()
    except OSError:
        return out
    for name, step in (('__jump_table', 16), ('.static_call_sites', 8)):
        for l in secs.split('\n'):
            f = l.replace('[', ' ').replace(']', ' ').split()
            if len(f) > 5 and f[1] == name:
                vma, off, size = int(f[3], 16), int(f[4], 16), int(f[5], 16)
                for i in range(0, size, step):
                    rel = struct.unpack_from('<i', data, off + i)[0]
                    out.add((vma + i + rel) & (2 ** 64 - 1))
    return out


class Stub:
    """The few words of the gdb remote protocol this needs."""
    def __init__(self, path, wait=20):
        end = time.time() + wait
        while True:
            try:
                self.s = socket.socket(socket.AF_UNIX); self.s.connect(path); break
            except OSError:
                if time.time() > end:
                    raise
                time.sleep(.1)
        self.buf, self.ack = b'', True
        self.ask('QStartNoAckMode'); self.ack = False

    def send(self, data):
        d = data.encode()
        self.s.sendall(b'$' + d + b'#' + b'%02x' % (sum(d) & 255))

    def recv(self, timeout=None):
        """The next packet's text; None when the machine is gone or nothing came in time."""
        self.s.settimeout(timeout)
        while True:
            a = self.buf.find(b'$'); b = self.buf.find(b'#', a + 1) if a >= 0 else -1
            if a >= 0 and b >= 0 and len(self.buf) >= b + 3:
                body = self.buf[a + 1:b]; self.buf = self.buf[b + 3:]
                if self.ack:
                    self.s.sendall(b'+')
                return body.decode('latin-1')
            try:
                d = self.s.recv(65536)
            except (socket.timeout, ConnectionError):
                return None
            if not d:
                return None
            self.buf += d

    def ask(self, data, timeout=30):
        self.send(data)
        return self.recv(timeout)

    def regs(self):
        r = self.ask('g') or ''
        return {n: int.from_bytes(bytes.fromhex(r[16 * i:16 * i + 16]), 'little') for i, n in enumerate(REGS)} if len(r) >= 16 * len(REGS) else None

    def mem(self, addr, n):
        r = self.ask(f'm{addr:x},{n:x}')
        try:
            return bytes.fromhex(r) if r and not r.startswith('E') else None
        except ValueError:
            return None


def big(g, addr, n):
    """n bytes of guest memory, or None where any of it is no memory."""
    out = b''
    while len(out) < n:
        m = g.mem(addr + len(out), min(1024, n - len(out)))
        if m is None:
            return None
        out += m
    return out


def objects(g, plan, args, data):
    """The bytes of every object of the plan (replay.py) that the real pointers lead to: {object: [address, bytes]}.
    From the arguments and from the kernel's variables, then along the pointers the plan names."""
    img, nodes = {}, {n['id']: n for n in plan['nodes']}
    todo = [(p['node'], args[i] - p['at']) for i, p in enumerate(plan['params']) if p['role'] == 'node']
    todo += [(n['id'], data[n['sym']][0]) for n in plan['nodes'] if n['sym'] and len(data.get(n['sym'], [])) == 1]
    while todo:
        i, addr = todo.pop(0)
        if i in img or addr >> 47 != 0x1ffff or nodes[i]['size'] > 1 << 16:
            continue
        m = big(g, addr, nodes[i]['size'])
        if m is None:
            continue
        img[i] = [addr, m.hex()]
        todo += [(q['ref'], int.from_bytes(m[q['off']:q['off'] + 8], 'little')) for q in nodes[i]['ptrs'] if q['to'] == 'node' and q['off'] + 8 <= len(m)]
    return img


def run(a, want, where, moving, plans=None, data=None):
    plans, data = plans or {}, data or {}
    """One boot with breakpoints on the functions `want`; (note, functions called -> times, calls, what the guest printed)."""
    count = {}
    at = {where[n][0]: n for n in want if len(where.get(n, [])) == 1}
    skipped = sorted(n for ad, n in at.items() if any(ad + k in moving for k in range(5)))
    at = {ad: n for ad, n in at.items() if n not in set(skipped)}
    work = Path(tempfile.mkdtemp(prefix='anvil-real.'))
    (work / 'initrd').write_bytes(cpio({'init': (0o100755, Path(a.init).read_bytes())}))
    sock, log = str(work / 'gdb.sock'), work / 'serial.log'
    q = subprocess.Popen(['qemu-system-x86_64', '-enable-kvm', '-cpu', 'host', '-m', str(a.memory), '-smp', '1', '-nodefaults', '-no-reboot', '-display', 'none',
                          '-serial', f'file:{log}', '-kernel', a.kernel, '-initrd', str(work / 'initrd'), '-append', 'console=ttyS0,115200 reboot=t panic=-1 rdinit=/init',
                          '-S', '-gdb', f'unix:{sock},server=on,wait=off'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    hits, note, t0 = [], {}, time.time()
    try:
        g = Stub(sock)
        g.ask('?')
        # Kernel addresses mean nothing until the kernel has its page tables: run to --after on a hardware breakpoint
        # (the processor compares addresses itself), then put the others in. With thousands of breakpoints --after must
        # be `rest_init` or later: before that the kernel rewrites its own instructions for this processor
        # (alternatives, static calls), and a breakpoint byte in the way stopped the boot with a stack dump (boot-all-1).
        start = where[a.after][0]
        note['hw'] = g.ask(f'Z1,{start:x},1'); g.send('c'); note['at_start'] = g.recv(30)
        g.ask(f'z1,{start:x},1')
        bad = [n for ad, n in at.items() if g.ask(f'Z0,{ad:x},1') != 'OK']
        note.update(wanted=len(want), with_a_place=len(at), left_out_rewritten=len(skipped), not_set=bad[:20], not_set_count=len(bad), after=a.after)
        g.send('c')
        while time.time() - t0 < a.seconds:
            r = g.recv(max(1, a.seconds - (time.time() - t0)))
            if r is None or r[:1] in 'WX':
                note['ended'] = 'the machine went away' if r is None else 'exit ' + r
                break
            if r[:1] not in 'TS':
                continue
            rg = g.regs()
            if rg is None:
                break
            n = at.get(rg['rip'])
            if n is None:
                note['strange_stop'] = note.get('strange_stop', 0) + 1
                g.send('c'); continue
            h = dict(name=n, n=len(hits), args=[rg[x] for x in ARGS], sp=rg['rsp'])
            if n in plans:
                h['image'] = objects(g, plans[n], h['args'], data)
            if a.objects:
                h['behind'] = [(m.hex() if (m := g.mem(v, a.objects)) is not None else None) if v >> 47 == 0x1ffff else None for v in h['args']]
            hits.append(h)
            count[n] = count.get(n, 0) + 1
            if count[n] >= a.calls:
                g.ask(f'z0,{rg["rip"]:x},1'); g.send('c')
            else:      # step off the breakpoint, put it back, go on
                g.ask(f'z0,{rg["rip"]:x},1'); g.send('s'); g.recv(10); g.ask(f'Z0,{rg["rip"]:x},1'); g.send('c')
        else:
            note['ended'] = 'time limit'
    finally:
        q.kill(); out = q.communicate()[0].decode('latin-1')[-400:]
    serial = log.read_text(errors='replace') if log.exists() else ''
    for p in work.iterdir():
        p.unlink()
    work.rmdir()
    note.update(seconds=round(time.time() - t0, 1), functions_called=len(count), calls_recorded=len(hits), qemu=out, finished='anvil-real: done' in serial,
                guest_said=[l for l in serial.split('\n') if 'anvil-real' in l or 'Run /init' in l or 'Kernel panic' in l or 'reboot' in l.lower()][:10])
    return note, count, hits, serial


def main():
    ap = argparse.ArgumentParser()
    for x in ('--kernel', '--map', '--init', '--names', '--out'):
        ap.add_argument(x, required=True)
    ap.add_argument('--calls', type=int, default=1); ap.add_argument('--objects', type=int, default=0)
    ap.add_argument('--seconds', type=int, default=120); ap.add_argument('--memory', type=int, default=512)
    ap.add_argument('--vmlinux', default='', help='the unpacked kernel: functions that start with an instruction the kernel rewrites are left out')
    ap.add_argument('--after', default='start_kernel', help='the breakpoints go in when the kernel reaches this function')
    ap.add_argument('--find-harmful', type=int, default=0, metavar='N', help='if the guest does not finish with all breakpoints in, find up to N functions '
                    'whose breakpoint is to blame (halving, one boot a step), leave them out and record without them')
    ap.add_argument('--plans', default='', help="replay.py's plans: at a call of a function that has one, the bytes of its objects are read too")
    a = ap.parse_args()
    plans = {p['name']: p for p in json.loads(Path(a.plans).read_text()) if 'why' not in p} if a.plans else {}
    data = {}
    where = {}
    for l in open(a.map):
        ad, t, n = l.split()[:3]
        if t in 'tT':
            where.setdefault(n, []).append(int(ad, 16))
        elif t in 'dDbBrR':
            data.setdefault(n, []).append(int(ad, 16))
    want = [l.strip() for l in open(a.names) if l.strip()]
    moving = rewritten(a.vmlinux) if a.vmlinux else set()
    harmful, boots = [], 0
    note, count, hits, serial = run(a, want, where, moving, plans, data)
    while not note['finished'] and len(harmful) < a.find_harmful:
        # Among the functions called before the guest died is one whose breakpoint did it. Halve that list.
        cand = [n for n in dict.fromkeys(h['name'] for h in hits)]
        base = [n for n in want if n not in set(cand)]
        ok_base = run(a, base, where, moving)[0]['finished']; boots += 1
        if not ok_base:
            cand, base = [n for n in want if len(where.get(n, [])) == 1], []
        while len(cand) > 1:
            half = cand[:len(cand) // 2]
            bad = not run(a, base + half, where, moving)[0]['finished']; boots += 1
            cand = half if bad else cand[len(cand) // 2:]
            print('  halving:', len(cand), 'left', flush=True)
        harmful.append(cand[0]); print('harmful:', cand[0], flush=True)
        want = [n for n in want if n != cand[0]]
        note, count, hits, serial = run(a, want, where, moving, plans, data); boots += 1
    note.update(left_out_harmful=harmful, boots_to_find_them=boots)
    Path(a.out).write_text(json.dumps(dict(note=note, called=sorted(count), hits=hits), indent=0))
    (Path(a.out).with_suffix('.serial.log')).write_text(serial)
    print(json.dumps({k: v for k, v in note.items() if k != 'qemu'}, indent=1))


if __name__ == '__main__':
    main()
