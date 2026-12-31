#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""A-VM1, second step: the Rust in place of the C, inside the booted lab kernel.

One boot per function. At the function's first real call the machine is kept as a snapshot. From that state:
  C twice         run to the return; return value and all memory saved (is the C steady with itself here?)
  each Rust file  its machine code is written over a part of the kernel nothing uses in that time, the processor is
                  sent into it instead of into the C, it runs to the same return address; the borrowed part is put
                  back; return value and all memory compared with the C's
The Rust is the stored translation as the checker compiles it (same text, same options), linked against the kernel's
own symbols at the borrowed address. Dead stack is zeroed and the host's clock record left out (judge.py).

    enter.py --kernel bzImage --vmlinux vmlinux --map System.map --init INIT --src DIR --names FILE --out OUT.json
DIR holds NAME.rs (and optionally NAME.plant.rs, a copy with one planted defect) and meta.json with the rustc command.
Runs in the sandbox with KVM (ram_scope vm, private_net).
Written with AI assistance (Claude)."""
import argparse, json, re, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'anvil-real'))
from record import Stub, cpio
from judge import monitor, differing, told, clear_dead_stack, PAGE

WIDTH = {'bool': 8, 'u8': 8, 'i8': 8, 'u16': 16, 'i16': 16, 'u32': 32, 'i32': 32, 'c_int': 32, 'c_uint': 32}


def ret_bits(src, name):
    """How many bits of the return register mean something: from the translation's own signature."""
    m = re.search(r'fn\s+' + re.escape(name) + r'\s*\((?:[^()]|\([^()]*\))*\)\s*(?:->\s*([^{]+?))?\s*\{', src, re.S)
    if not m:
        return 64
    t = (m.group(1) or '').strip()
    return 0 if not t or t == '()' or t == '!' else WIDTH.get(t.split('::')[-1], 64)


def build(a, name, rs, at, room, work, rustc):
    """Machine code of the translation, placed at `at`. (bytes, entry address) or (None, why)."""
    lib = work / 'libcand.a'
    r = subprocess.run([*rustc, '-C', 'no-redzone=y', '-C', 'force-unwind-tables=no', '-o', str(lib), str(rs)], capture_output=True, text=True, cwd=work)
    if r.returncode:
        return None, 'rustc: ' + r.stderr[-300:]
    subprocess.run(['objcopy', f'--redefine-sym={name}=anvil_rs_{name}', str(lib)], check=True)
    (work / 'at.ld').write_text(f'INCLUDE "{a.symbols}"\n' + 'SECTIONS { . = 0x%x; .all : { *(.text .text.*) *(.rodata .rodata.*) *(.data .data.*) *(.got .got.*) *(.got.plt) *(.bss .bss.*) *(COMMON) }\n'
                                ' /DISCARD/ : { *(.eh_frame*) *(.comment) *(.note*) *(.debug*) *(.llvm*) } }\n' % at)
    elf = work / 'cand.elf'
    r = subprocess.run(['ld', '-static', '-T', str(work / 'at.ld'), '-u', f'anvil_rs_{name}', '-e', f'anvil_rs_{name}', '--gc-sections',
                        '-o', str(elf), str(lib)], capture_output=True, text=True)
    if r.returncode:
        return None, 'ld: ' + ' | '.join(l for l in r.stderr.split('\n') if l)[-400:]
    subprocess.run(['objcopy', '-O', 'binary', '-j', '.all', str(elf), str(work / 'cand.bin')], check=True)
    blob = (work / 'cand.bin').read_bytes()
    if not blob or len(blob) > room:
        return None, f'{len(blob)} bytes do not fit into the {room} borrowed'
    nm = subprocess.run(['nm', str(elf)], capture_output=True, text=True).stdout
    entry = next((int(l.split()[0], 16) for l in nm.split('\n') if l.endswith(f' anvil_rs_{name}')), None)
    return (blob, entry) if entry else (None, 'no entry in the linked file')


def write(g, at, data):
    return all(g.ask(f'M{at + i:x},{len(data[i:i + 512]):x}:' + data[i:i + 512].hex()) == 'OK' for i in range(0, len(data), 512))


def read(g, at, n):
    out = b''
    for i in range(0, n, 1024):
        m = g.mem(at + i, min(1024, n - i))
        if m is None:
            return None
        out += m
    return out


def run_to(g, ret, sp, limit):
    g.ask(f'Z1,{ret:x},1'); end = time.time() + limit; got = None
    g.send('c')
    while time.time() < end:
        s = g.recv(max(.1, end - time.time()))
        if s is None or s[:1] not in 'TS':
            break
        x = g.regs()
        if x and x['rip'] == ret and x['rsp'] == sp:
            got = x; break
        if s[:3] not in ('T05', 'S05'):      # a fault inside, not our breakpoint
            got = dict(x or {}, fault=s[:3]); break
        g.send('s'); g.recv(10); g.send('c')
    if got is None:
        g.s.sendall(b'\x03'); g.recv(5)
    g.ask(f'z1,{ret:x},1')
    return got


def call(a, g, rg, flags, mask, files, built, victim, work):
    """One real call judged: the C twice from a snapshot, then every built Rust in its place from the same snapshot."""
    r = {}
    ret = int.from_bytes(g.mem(rg['rsp'], 8), 'little'); sp = rg['rsp'] + 8
    fl = int.from_bytes(bytes.fromhex(flags[:8]), 'little') & ~0x200
    g.ask('P11=' + fl.to_bytes(4, 'little').hex())
    monitor(g, 'savevm at_call'); size = a.memory << 20
    rets = []
    for k in (1, 2):
        if k > 1:
            monitor(g, 'loadvm at_call')
        got = run_to(g, ret, sp, a.limit)
        if got is None or 'fault' in got:
            return dict(outcome='the C did not return' if got is None else 'the C stopped with ' + got['fault'])
        rets.append(got['rax'] & mask); clear_dead_stack(g, sp)
        monitor(g, f'pmemsave 0 {size} "{work}/m{k}"')
    d12 = differing(work / 'm1', work / 'm2')
    r.update(outcome='ok', args=[rg[x] for x in ('rdi', 'rsi', 'rdx')], c_returned=rets, c_steady=rets[0] == rets[1] and len(d12) <= 1, c_pages_differ=len(d12))
    for tag, _ in files:
        blob, entry = built[tag]
        if blob is None:
            r[tag] = dict(outcome='not built: ' + built[tag][1]); continue
        monitor(g, 'loadvm at_call')
        old = read(g, victim[0], len(blob))
        if old is None or not write(g, victim[0], blob):
            r[tag] = dict(outcome='could not write into the guest'); continue
        g.ask('P10=' + entry.to_bytes(8, 'little').hex())
        got = run_to(g, ret, sp, a.limit)
        if got is None or 'fault' in got:
            r[tag] = dict(outcome='did not return' if got is None else 'stopped with ' + got['fault'], at=hex(got.get('rip', 0)) if got else None, told=True, bytes=len(blob))
            continue
        write(g, victim[0], old); clear_dead_stack(g, sp)
        monitor(g, f'pmemsave 0 {size} "{work}/m3"')
        r[tag] = dict(outcome='ran', bytes=len(blob), returned=got['rax'] & mask, **told(work / 'm1', work / 'm2', work / 'm3', rets[0], got['rax'] & mask))
    return r


def one(a, name, addr, start, victim, work, rustc):
    r = dict(name=name); t0 = time.time(); src = Path(a.src)
    files = [('rust', src / f'{name}.rs')] if (src / f'{name}.rs').exists() else []
    files += [(f.name[len(name) + 1:-3], f) for f in sorted(src.glob(f'{name}.plant*.rs')) if a.plants and f.name != f'{name}.plant.rs'] if a.plants else \
             [('plant', src / f'{name}.plant.rs')] if (src / f'{name}.plant.rs').exists() else []
    built = {}
    for tag, f in files:
        w = work / tag; w.mkdir()
        built[tag] = build(a, name, f, victim[0], victim[1], w, rustc)
        for p in w.iterdir():
            p.unlink()
        w.rmdir()
    bits = ret_bits(files[0][1].read_text(), name) if files else 64; mask = (1 << bits) - 1
    (work / 'initrd').write_bytes(cpio({'init': (0o100755, Path(a.init).read_bytes())}))
    sock, disk = str(work / 'gdb.sock'), work / 'snap.qcow2'
    subprocess.run(['qemu-img', 'create', '-q', '-f', 'qcow2', str(disk), '2G'], check=True)
    q = subprocess.Popen(['qemu-system-x86_64', '-enable-kvm', '-cpu', 'host', '-m', str(a.memory), '-smp', '1', '-nodefaults', '-no-reboot', '-display', 'none',
                          '-serial', f'file:{work}/serial.log', '-kernel', a.kernel, '-initrd', str(work / 'initrd'), '-append', 'console=ttyS0,115200 reboot=t panic=-1 rdinit=/init',
                          '-drive', f'if=none,id=snap,format=qcow2,file={disk}', '-S', '-gdb', f'unix:{sock},server=on,wait=off'],
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        g = Stub(sock); g.ask('?')
        g.ask(f'Z1,{start:x},1'); g.send('c')
        if g.recv(60) is None:
            return dict(r, outcome='the kernel did not come up')
        g.ask(f'z1,{start:x},1'); g.ask(f'Z1,{addr:x},1'); g.send('c'); stop = g.recv(a.seconds)
        rg = g.regs() if stop and stop[:1] in 'TS' else None
        if rg is None or rg['rip'] != addr:
            return dict(r, outcome='never called by the workload')
        calls = []
        while True:
            g.ask(f'z1,{addr:x},1')
            flags = g.ask('p11')
            c = call(a, g, rg, flags, mask, files, built, victim, work)
            calls.append(c)
            if len(calls) >= a.calls or c['outcome'] != 'ok':
                break
            # On to the next real call: the state at this call again, interrupts as they were, one step in, then wait.
            monitor(g, 'loadvm at_call'); g.ask('P11=' + flags[:8])
            g.send('s'); g.recv(10); g.ask(f'Z1,{addr:x},1'); g.send('c'); stop = g.recv(a.seconds)
            rg = g.regs() if stop and stop[:1] in 'TS' else None
            if rg is None or rg['rip'] != addr:
                break
        r.update(calls[0]); r['ret_bits'] = bits
        if a.calls > 1:
            r['calls'] = calls
        r['secs'] = round(time.time() - t0, 1)
        return r
    except Exception as e:
        q.kill(); said = (q.communicate()[0] or b'').decode('utf8', 'replace').strip()      # what the machine said when it went
        log = Path(work / 'serial.log'); tail = log.read_text(errors='replace')[-400:] if log.exists() else ''
        return dict(r, outcome=f'failed: {type(e).__name__}: {e}'[:300], machine=said[-400:], serial=tail)
    finally:
        q.kill()
        if q.stdout and not q.stdout.closed:
            q.communicate()
        q.wait()
        for p in work.iterdir():
            p.unlink()


def main():
    ap = argparse.ArgumentParser()
    for n in ('kernel', 'vmlinux', 'map', 'init', 'src', 'names', 'out'):
        ap.add_argument('--' + n, required=True)
    ap.add_argument('--after', default='rest_init'); ap.add_argument('--memory', type=int, default=256)
    ap.add_argument('--plants', action='store_true', help='every planted defect NAME.plantN.rs, not only NAME.plant.rs'); ap.add_argument('--calls', type=int, default=1, help='how many real calls of each function are judged'); ap.add_argument('--seconds', type=float, default=40); ap.add_argument('--limit', type=float, default=3)
    ap.add_argument('--victim', required=True, help='a function nothing calls during the trial, whose place the Rust borrows')
    a = ap.parse_args()
    syms = sorted((int(p[0], 16), p[2]) for p in (l.split() for l in Path(a.map).read_text().split('\n')) if len(p) == 3 and p[1] in 'tT')
    where = {}
    for ad, n in syms:
        where.setdefault(n, []).append(ad)
    i = next(k for k, (ad, n) in enumerate(syms) if n == a.victim)
    victim = (syms[i][0], syms[i + 1][0] - syms[i][0])
    # Every name of the kernel that stands for one address, private ones too (a translation names `sparse_irqs`, which
    # is private to its file): the linker gets them as plain numbers.
    every = {}
    for l in Path(a.map).read_text().split('\n'):
        p = l.split()
        if len(p) == 3 and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.]*', p[2]):      # with a dot: a variable inside a function (`bad_page.resume`)
            every.setdefault(p[2], set()).add(p[0])
    a.symbols = str(Path(tempfile.mkdtemp(prefix='anvil-vm-syms.')) / 'syms.ld')
    Path(a.symbols).write_text(''.join(f'PROVIDE("{n}" = 0x{next(iter(v))});\n' for n, v in every.items() if len(v) == 1))
    rustc = json.loads((Path(a.src) / 'meta.json').read_text())['rustc']
    print('borrowed:', a.victim, hex(victim[0]), victim[1], 'bytes', flush=True)
    rows = []
    for name in [n for n in Path(a.names).read_text().split() if n]:
        work = Path(tempfile.mkdtemp(prefix='anvil-vm.'))
        rows.append(one(a, name, where[name][0], where[a.after][0], victim, work, rustc)); work.rmdir()
        r = rows[-1]; print(len(rows), r['name'], len(r.get('calls', [])), r['outcome'], 'C', r.get('c_returned'), 'steady', r.get('c_steady'), '| rust', r.get('rust'), '| plant', r.get('plant'), flush=True)
        json.dump(rows, open(a.out, 'w'), indent=1)


if __name__ == '__main__':
    main()
