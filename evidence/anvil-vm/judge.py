#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""A-VM1, first step: can a function be judged inside the booted lab kernel? (owner's choice of 30 Dec 2026, fork 5a)

One boot per function. The virtual machine runs until the function is really called (a hardware breakpoint, nothing is
written into the guest). There the whole machine is kept as a snapshot. Then, twice from that same state: run to the
function's return, write down what it returned and save all of the guest's memory. The two runs are compared with each
other (is the C a steady judge of itself here?) and with the memory at the call (how much does it change?).
The same two steps with the Rust in place of the C are the judgement itself; that is the next step, not in this file.

    judge.py --kernel bzImage --map System.map --init INIT --names FILE --out OUT.json [--after rest_init] [--memory 256]
Runs in the sandbox with KVM (ram_scope vm, private_net); needs no network.
Written with AI assistance (Claude)."""
import argparse, json, os, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'anvil-real'))
from record import Stub, cpio, REGS

PAGE = 4096


def monitor(g, words, timeout=120):
    """A command for QEMU's monitor, sent through the debugger port; what it printed."""
    g.send('qRcmd,' + words.encode().hex())
    said, end = '', time.time() + timeout
    while time.time() < end:
        r = g.recv(timeout)
        if r is None:
            return None
        if r == 'OK' or r[:1] == 'E':
            return said if r == 'OK' else said + ' !' + r
        if r[:1] == 'O':
            said += bytes.fromhex(r[1:]).decode('latin-1')
    return None


def differing(a, b):
    """Page numbers on which two memory dumps differ."""
    out = []
    with open(a, 'rb') as fa, open(b, 'rb') as fb:
        i = 0
        while True:
            x, y = fa.read(PAGE * 256), fb.read(PAGE * 256)
            if not x:
                break
            if x != y:
                out += [i + k for k in range(len(x) // PAGE) if x[k * PAGE:(k + 1) * PAGE] != y[k * PAGE:(k + 1) * PAGE]]
            i += 256
    return out


def bytes_differing(a, b, pages):
    """[(page, offset in it, bytes of the first run, of the second)] for the first differing stretch of each page."""
    out = []
    with open(a, 'rb') as fa, open(b, 'rb') as fb:
        for p in pages:
            fa.seek(p * PAGE); fb.seek(p * PAGE); x, y = fa.read(PAGE), fb.read(PAGE)
            i = next(k for k in range(PAGE) if x[k] != y[k]); n = sum(x[k] != y[k] for k in range(PAGE))
            out.append((p, i, n, x[i & ~7:(i & ~7) + 16].hex(), y[i & ~7:(i & ~7) + 16].hex()))
    return out


def told(c1, c2, other, c_ret, other_ret):
    """Is `other` told apart from the C? Bytes on which the C's two runs differ from each other count for nothing."""
    pages = differing(c1, other); n = 0; where = []
    with open(c1, 'rb') as f1, open(c2, 'rb') as f2, open(other, 'rb') as f3:
        for p in pages:
            for f in (f1, f2, f3):
                f.seek(p * PAGE)
            x, y, z = f1.read(PAGE), f2.read(PAGE), f3.read(PAGE)
            # The clock the host writes is a record of several fields; the two C runs differ in some of its bytes, a third
            # run in others. The 64 bytes around a byte on which the C differs from itself are left out.
            out = set()
            for k in range(PAGE):
                if x[k] != y[k]:
                    out.update(range((k & ~63) - 64, (k & ~63) + 128))
            bad = [k for k in range(PAGE) if x[k] != z[k] and k not in out]
            n += len(bad)
            if bad and len(where) < 6:      # the first stretch of each page: where, what the C left, what the other left
                k = bad[0] & ~7
                where.append((p, bad[0], len(bad), x[k:k + 24].hex(), z[k:k + 24].hex()))
    return dict(return_differs=c_ret != other_ret, bytes_differ=n, told=c_ret != other_ret or n > 0, where=where)


def clear_dead_stack(g, sp, size=16384):
    """What a function leaves below the stack pointer after it returned is nobody's: a right translation leaves other
    bytes there than the C. Zeroed before the memory is saved, from the bottom of this 16 KiB stack up to the pointer."""
    base, ok = sp & ~(size - 1), True
    for at in range(base, sp, 1024):
        n = min(1024, sp - at)
        ok &= g.ask(f'M{at:x},{n:x}:' + '00' * n) == 'OK'
    return ok


def one(a, name, addr, start, work):
    r = dict(name=name); t0 = time.time()
    (work / 'initrd').write_bytes(cpio({'init': (0o100755, Path(a.init).read_bytes())}))
    sock, log, disk = str(work / 'gdb.sock'), work / 'serial.log', work / 'snap.qcow2'
    for p in (Path(sock), log, disk):
        p.unlink(missing_ok=True)
    subprocess.run(['qemu-img', 'create', '-q', '-f', 'qcow2', str(disk), '2G'], check=True)
    q = subprocess.Popen(['qemu-system-x86_64', '-enable-kvm', '-cpu', 'host', '-m', str(a.memory), '-smp', '1', '-nodefaults', '-no-reboot', '-display', 'none',
                          '-serial', f'file:{log}', '-kernel', a.kernel, '-initrd', str(work / 'initrd'), '-append', 'console=ttyS0,115200 reboot=t panic=-1 rdinit=/init',
                          '-drive', f'if=none,id=snap,format=qcow2,file={disk}', '-S', '-gdb', f'unix:{sock},server=on,wait=off'],
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        g = Stub(sock); g.ask('?')
        g.ask(f'Z1,{start:x},1'); g.send('c')
        if g.recv(60) is None:
            return dict(r, outcome='the kernel did not come up')
        g.ask(f'z1,{start:x},1')
        if g.ask(f'Z1,{addr:x},1') != 'OK':
            return dict(r, outcome='breakpoint not set')
        g.send('c'); stop = g.recv(a.seconds)
        if stop is None or stop[:1] not in 'TS':
            return dict(r, outcome='never called by the workload', secs=round(time.time() - t0, 1))
        rg = g.regs()
        if rg is None or rg['rip'] != addr:
            return dict(r, outcome='stopped somewhere else')
        g.ask(f'z1,{addr:x},1')
        back = g.mem(rg['rsp'], 8)
        if back is None:
            return dict(r, outcome='no return address')
        ret = int.from_bytes(back, 'little'); sp = rg['rsp'] + 8
        r.update(args=[rg[x] for x in ('rdi', 'rsi', 'rdx', 'rcx', 'r8', 'r9')], called_after=round(time.time() - t0, 1))
        if a.irqoff:
            # Interrupts are held off for the length of the call (the flag IF is cleared at the call, in the snapshot too):
            # a timer tick that lands inside one run and not the other changed up to 49 pages (c-with-itself-23.json).
            fl = g.ask('p11'); r['flags'] = fl
            v = int.from_bytes(bytes.fromhex(fl[:8]), 'little') & ~0x200
            r['flags_set'] = g.ask('P11=' + v.to_bytes(4, 'little').hex())
        t = time.time(); said = monitor(g, 'savevm at_call'); r['secs_snapshot'] = round(time.time() - t, 2)
        if said is None or '!' in said or 'rror' in said:
            return dict(r, outcome='no snapshot: ' + str(said)[:200])
        size = a.memory << 20
        monitor(g, f'pmemsave 0 {size} "{work}/m0"')
        runs = []
        for k in (1, 2):
            if k > 1:
                t = time.time(); said = monitor(g, 'loadvm at_call'); r['secs_back'] = round(time.time() - t, 2)
                if said is None or '!' in said or 'rror' in said:
                    return dict(r, outcome='snapshot not put back: ' + str(said)[:200])
            g.ask(f'Z1,{ret:x},1'); t = time.time(); end = t + a.limit; got = None
            g.send('c')
            while time.time() < end:
                s = g.recv(max(.1, end - time.time()))
                if s is None or s[:1] not in 'TS':
                    break
                x = g.regs()
                if x and x['rip'] == ret and x['rsp'] == sp:
                    got = x; break
                g.send('s'); g.recv(10); g.send('c')      # the same address reached by someone else: go on
            if got is None:
                g.s.sendall(b'\x03'); g.recv(5)
                g.ask(f'z1,{ret:x},1')
                return dict(r, outcome=f'did not return within {a.limit} s (it waits, sleeps or never comes back)', secs=round(time.time() - t0, 1))
            g.ask(f'z1,{ret:x},1')
            runs.append(dict(rax=got['rax'], secs=round(time.time() - t, 4)))
            r['stack_cleared'] = clear_dead_stack(g, sp)
            monitor(g, f'pmemsave 0 {size} "{work}/m{k}"')
        if a.empty:
            # A replacement that does nothing: from the same snapshot, leave the function at once with 0. Does the judge see it?
            monitor(g, 'loadvm at_call')
            for reg, v in ((16, ret), (7, sp), (0, 0)):
                g.ask(f'P{reg:x}=' + v.to_bytes(8, 'little').hex())
            clear_dead_stack(g, sp)
            monitor(g, f'pmemsave 0 {size} "{work}/m3"')
            r['empty'] = told(work / 'm1', work / 'm2', work / 'm3', runs[0]['rax'], 0)
        d12, d01 = differing(work / 'm1', work / 'm2'), differing(work / 'm0', work / 'm1')
        r.update(outcome='ok', returned=[x['rax'] for x in runs], same_return=runs[0]['rax'] == runs[1]['rax'], pages_changed=len(d01), pages_differ_between_runs=len(d12),
                 differ_at=d12[:8], bytes_differ=bytes_differing(work / 'm1', work / 'm2', d12[:8]), steady=runs[0]['rax'] == runs[1]['rax'] and not d12, secs_run=[x['secs'] for x in runs], secs=round(time.time() - t0, 1))
        return r
    except Exception as e:
        return dict(r, outcome=f'failed: {type(e).__name__}: {e}'[:200])
    finally:
        q.kill(); q.communicate()
        for p in work.iterdir():
            p.unlink()


def main():
    ap = argparse.ArgumentParser()
    for n in ('kernel', 'map', 'init', 'names', 'out'):
        ap.add_argument('--' + n, required=True)
    ap.add_argument('--irqoff', action='store_true', help='hold interrupts off while the function runs')
    ap.add_argument('--empty', action='store_true', help='also try a replacement that returns 0 at once')
    ap.add_argument('--after', default='rest_init'); ap.add_argument('--memory', type=int, default=256)
    ap.add_argument('--seconds', type=float, default=40, help='how long to wait for the call'); ap.add_argument('--limit', type=float, default=3, help='how long the function may run')
    a = ap.parse_args()
    where = {}
    for line in Path(a.map).read_text().split('\n'):
        p = line.split()
        if len(p) == 3 and p[1] in 'tT':
            where.setdefault(p[2], []).append(int(p[0], 16))
    rows = []
    for name in [n for n in Path(a.names).read_text().split() if n]:
        if len(where.get(name, [])) != 1:
            rows.append(dict(name=name, outcome='no single place in the kernel (inlined everywhere, or several of that name)'))
        else:
            work = Path(tempfile.mkdtemp(prefix='anvil-vm.'))
            rows.append(one(a, name, where[name][0], where[a.after][0], work)); work.rmdir()
        r = rows[-1]; print(len(rows), r['name'], r['outcome'], r.get('returned'), 'changed', r.get('pages_changed'), 'differ', r.get('pages_differ_between_runs'), r.get('secs'), flush=True)
        json.dump(rows, open(a.out, 'w'), indent=1)


if __name__ == '__main__':
    main()
