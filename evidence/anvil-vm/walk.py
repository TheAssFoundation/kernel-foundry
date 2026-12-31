#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""A-LOG2 to A-LOG6: the log as the judge, and states pushed until the branches have run.

One boot per function. At each real call of the function the machine is kept as a snapshot. From it:
  the C, stepped        its log (trace.py): branches, calls in order, writes, return. Once more at full speed: the
                        same result? (then the stepping did not disturb it, and the bytes that differ by themselves,
                        the host's clock record, are known)
  states pushed         for every conditional jump of the function that has gone only one way: the comparison in
                        front of it is read from the log, the memory cell or argument it looked at is found by walking
                        back through the log, and that cell is set to the values at which the comparison turns. Each
                        such state is the real call with one or more cells changed. The C is stepped from it:
                          the C breaks (a fault, a BUG, a warning's trap, no return)  -> the state is thrown out
                          no new branch                                                -> dropped
                          a new branch                                                 -> kept
  each Rust file        from every kept state, the same start exactly (snapshot + the same cells): stepped in the
                        place of the C, and compared with the C's log:
                          return value; all memory afterwards; the calls that leave the code, in order, with their
                          arguments; the memory written so far at each such call
A branch that never ran is UNKNOWN and listed.

    walk.py --kernel bzImage --vmlinux vmlinux --map System.map --init INIT --src DIR --names FILE --arity arity.json
            --victim FUNCTION --out OUT.json [--logs DIR] [--plants] [--calls N] [--states N]
Runs in the sandbox with KVM (ram_scope vm, private_net).
Written with AI assistance (Claude)."""
import argparse, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'anvil-real'))
from record import Stub, cpio
from judge import monitor, differing, clear_dead_stack
import enter as E
import trace as T

KERNEL = 0xffff800000000000
REGNUM = dict(rdi=5, rsi=4, rdx=3, rcx=2, r8=8, r9=9)
GUARDS = ('exc_page_fault', 'exc_general_protection', 'exc_invalid_op', 'exc_double_fault', 'panic', 'oops_enter', 'exc_divide_error', 'exc_stack_segment', 'do_exit')


def ints(ins):
    out = []
    for o in ins.ops:
        if re.fullmatch(r'-?(0x[0-9a-f]+|\d+)', o):
            out.append(int(o, 0))
    return out


def chase(steps, j, name, lo_stack, entry_sp, depth=0):
    """Where the value of register `name` at step j came from: ('mem', ea, size, value) | ('reg', name, value) | None."""
    full = T.ALIAS[name][0]
    for t in range(j - 1, max(j - 120, -1), -1):
        ins, mems, _ = steps[t]
        if ins.kind == 'call' and full in ('rax', 'rcx', 'rdx', 'rsi', 'rdi', 'r8', 'r9', 'r10', 'r11'):
            return None      # what a called function handed back or destroyed: nothing here to set
        if not ins.ops or ins.ops[0] not in T.ALIAS or T.ALIAS[ins.ops[0]][0] != full:
            continue
        if ins.m in T.MOVES or ins.m.startswith('cmov'):
            src = next((m for m in mems if m[0] == 1), None)
            if src and src[3] is not None:
                return ('mem', src[1], src[2], int.from_bytes(src[3], 'little'))
            if len(ins.ops) > 1 and ins.ops[1] in T.ALIAS and depth < 6:
                return chase(steps, t, ins.ops[1], lo_stack, entry_sp, depth + 1)
            return None
        if ins.m in T.FLAGS or ins.m in ('not', 'rol', 'ror', 'bswap'):
            src = next((m for m in mems if m[0] == 1), None)
            if src and src[3] is not None and ins.m in ('add', 'or', 'and', 'xor', 'sub'):
                return ('mem', src[1], src[2], int.from_bytes(src[3], 'little'))
            if ins.m == 'xor' and len(ins.ops) > 1 and ins.ops[1] == ins.ops[0]:
                return None
            continue
        return None
    if full in REGNUM:
        return ('reg', full, steps[0][2][full])
    return None


def candidates(log, at, lo_stack, entry_sp, fixed):
    """Changes that may turn the conditional jump at `at` the other way: [(what, change)]."""
    steps = log['steps']
    i = next((k for k in range(len(steps) - 1, -1, -1) if steps[k][0].at == at), None)
    if i is None:
        return []
    j = next((k for k in range(i - 1, max(i - 10, -1), -1) if steps[k][0].m in T.FLAGS), None)
    if j is None:
        return []
    ins, mems, regs = steps[j]
    imm = ints(ins); cells = []
    for k, ea, size, before in mems:
        if before is not None:
            cells.append(('mem', ea, size, int.from_bytes(before, 'little')))
    for o in ins.ops:
        if o in T.ALIAS:
            c = chase(steps, j, o, lo_stack, entry_sp)
            if c:
                cells.append(c)
    others = [c[3] if c[0] == 'mem' else c[2] for c in cells]
    out = []
    for c in cells:
        if c[0] == 'mem':
            _, ea, size, v = c
            if lo_stack <= ea < entry_sp + 4096 or fixed[0] <= ea < fixed[1] or size > 8:
                continue
            full = (1 << (8 * size)) - 1
            if size == 8 and v >= KERNEL:
                vals = [0]      # an address: only "no object" is tried; anything else sends the kernel into the dark
            else:
                vals = [x & full for i in imm for x in (i, i + 1, i - 1, v ^ i, v | i, v & ~i)] + [0, 1, (v + 1) & full, (v - 1) & full, v ^ 1, full, 1 << (8 * size - 1)] + [o & full for o in others]
            seen = set()
            for w in vals:
                if w != v and w not in seen and len(seen) < 12:
                    seen.add(w)
                    out.append((f'[{ea:#x}] {size} bytes = {w:#x} (was {v:#x})', ('mem', ea, w.to_bytes(size, 'little'))))
        else:
            _, name, v = c
            vals = [x & (2 ** 64 - 1) for i in imm for x in (i, i + 1, i - 1, v ^ i, v | i, v & ~i)] + [0, 1, v + 1, v ^ 1, 0xffffffff, 2 ** 64 - 1]
            if v >= KERNEL:
                vals = [0]
            seen = set()
            for w in vals:
                if w != v and w not in seen and len(seen) < 10:
                    seen.add(w)
                    out.append((f'{name} = {w:#x} (was {v:#x})', ('reg', REGNUM[name], w)))
    return out


def calls_of(log, arity, blob, lo_stack, hi_stack):
    """The calls that leave the code, as they can be compared between the C and a translation, with the memory written
    so far at each: [(name, args, {byte address: value})] and the last entry ('return', (), writes)."""
    out, cur, orig, kern = [], {}, {}, set()

    def effect():
        return {b: v for b, v in cur.items() if v != orig[b] and not (blob and blob[0] <= b < blob[1])}
    for e in log['events']:
        if e[0] == 'w':
            old, new = bytes.fromhex(e[2]), bytes.fromhex(e[3])
            # A stored address of the kernel's own data counts as that address; where the Rust stores an address of
            # its own code or constants instead (its own copy of a text: `name = "lapic-deadline"` in setup_APIC_timer,
            # told wrongly on 31 Dec, A-JUDGE2), that is taken like such an argument of a call: not compared by number.
            v8 = int.from_bytes(new, 'little') if len(new) == 8 else 0
            own = bool(blob) and blob[0] <= v8 < blob[1]
            for k in range(len(new)):
                orig.setdefault(e[1] + k, old[k]); cur[e[1] + k] = 'OWN' if own else new[k]
                (kern.add if v8 >= 0xffffffff80000000 and not own else kern.discard)(e[1] + k)
        elif e[0] == 'c' and not T.QUIET.search(e[1]):
            a = arity.get(e[1].split('+')[0]) if '+' not in e[1] else None
            args = []
            for v, bits in zip(e[2], a['p'] if a else []):
                if bits is None:
                    bits = 64
                if bits == 0 or bits == 64:
                    args.append('STACK' if lo_stack <= v < hi_stack else 'OWN' if blob and blob[0] <= v < blob[1] else v)
                else:
                    args.append(v & ((1 << bits) - 1))
            # The second return register counts only where it looks like the small half of a pair (nanoseconds beside
            # seconds): otherwise it is whatever the called function left there, often an address of the caller's stack.
            out.append((e[1], tuple(args), effect(), (e[3], e[6] if e[6] < 1 << 32 else None), frozenset(kern)))
    out.append(('return', (), effect(), None, frozenset(kern)))
    return out


def same_arg(c, r):
    return c == r or (r == 'OWN' and isinstance(c, int) and c >= 0xffffffff80000000)


def against_log(cc, rc):
    """The translation's calls and writes against the C's. None when they agree, else what differs first."""
    for k, (c, r) in enumerate(zip(cc, rc)):
        if c[0] != r[0] and not (r[0] == 'OWN' and c[0] != 'return'):
            return dict(by='calls', names=[c[0], r[0]], said=f'call {k + 1}: the C calls {c[0]}, the Rust {r[0]}' if 'return' not in (c[0], r[0]) else
                        f'the C makes {len(cc) - 1} calls, the Rust {len(rc) - 1}: after {k} the C {"returns" if c[0] == "return" else "calls " + c[0]}, the Rust {"returns" if r[0] == "return" else "calls " + r[0]}')
        if len(c[1]) != len(r[1]) or not all(same_arg(x, y) for x, y in zip(c[1], r[1])):
            show = lambda t: '(' + ', '.join(x if isinstance(x, str) else hex(x) for x in t) + ')'
            return dict(by='arguments', said=f'call {k + 1}, {c[0]}: the C passes {show(c[1])}, the Rust {show(r[1])}')
        if c[2] != r[2]:
            keys = sorted(b for b in set(c[2]) | set(r[2]) if c[2].get(b) != r[2].get(b) and not (r[2].get(b) == 'OWN' and b in c[4]))
            b = keys[0] if keys else None; hx = lambda x: 'an address of its own' if x == 'OWN' else '%#x' % x
            if keys:
              return dict(by='writes before a call' if c[0] != 'return' else 'writes', said=f'{"before call %d (%s)" % (k + 1, c[0]) if c[0] != "return" else "at the return"}: {len(keys)} bytes written differently, first [{b:#x}]: '
                        f'the C {hx(c[2][b]) if b in c[2] else "leaves it"}, the Rust {hx(r[2][b]) if b in r[2] else "leaves it"}')
        if c[3] != r[3]:
            # Same call, same arguments, same memory written before it, and the called function answers differently: a
            # clock or a counter of the machine. What follows depends on that answer and cannot be compared line by line.
            return dict(by=None, clock=c[0])
    if len(cc) != len(rc):
        return dict(by='calls', names=[x[0] for x in cc[len(rc):] + rc[len(cc):]], said=f'the C makes {len(cc) - 1} calls, the Rust {len(rc) - 1}')
    return None


def told_w(ref, other, ma, mb, c_ret, other_ret, lo, hi):
    """enter.told_v, and one thing more left out: a word that holds an address inside this task's own stack on both
    sides. The Rust's frame is laid out differently from the C's, so an address of a local variable that stays behind
    in kernel memory (a list entry that lived on the stack) differs rightly. Seen on ramfs_symlink."""
    d = E.told_v(ref, other, ma, mb, c_ret, other_ret)
    if not d['bytes_differ']:
        return d
    from judge import PAGE
    n, where = 0, []
    with open(ref, 'rb') as f1, open(other, 'rb') as f3, open(ma, 'rb') as fa, open(mb, 'rb') as fb:
        for p in differing(ref, other):
            for f in (f1, f3, fa, fb):
                f.seek(p * PAGE)
            x, z, u, v = f1.read(PAGE), f3.read(PAGE), fa.read(PAGE), fb.read(PAGE)
            out = set()
            if u != v:
                for k in range(PAGE):
                    if u[k] != v[k]:
                        out.update(range((k & ~63) - 64, (k & ~63) + 128))
            bad = []
            for k in range(PAGE):
                if x[k] != z[k] and k not in out:
                    w = k & ~7
                    if lo <= int.from_bytes(x[w:w + 8], 'little') < hi and lo <= int.from_bytes(z[w:w + 8], 'little') < hi:
                        continue
                    bad.append(k)
            n += len(bad)
            if bad and len(where) < 3:
                k = bad[0] & ~7
                where.append((p, bad[0], len(bad), x[k:k + 24].hex(), z[k:k + 24].hex()))
    return dict(return_differs=d['return_differs'], bytes_differ=n, told=d['return_differs'] or n > 0, where=where)


UNUSED = {}      # {name: places of the parameters its text never names}, from unused.json beside the translations (ease_in.py export)
ARGS = [('rdi', 'edi', 'di', 'dil'), ('rsi', 'esi', 'si', 'sil'), ('rdx', 'edx', 'dx', 'dl', 'dh'), ('rcx', 'ecx', 'cx', 'cl', 'ch'),
        ('r8', 'r8d', 'r8w', 'r8b'), ('r9', 'r9d', 'r9w', 'r9b')]
SETS = re.compile(r'mov|lea$|pop$|set')


def args_read(vmlinux, lo, hi):
    """Which of the six argument registers the machine code reads before it sets them, going down the listing: the
    arguments the built function really takes. [bool] * 6."""
    first = {}
    for at, i in sorted(T.disasm(vmlinux, lo, hi).items()):
        if i.kind in ('call', 'jmp', 'jcc', 'ret') or not i.ops:
            continue
        for k, names in enumerate(ARGS):
            if k in first:
                continue
            pat = r'\b(?:' + '|'.join(names) + r')\b'
            inside = any(re.search(pat, x) for o in i.ops for x in re.findall(r'\[[^\]]*\]', o))
            bare = [bool(re.fullmatch(pat, o)) for o in i.ops]
            if inside or any(bare[1:]):
                first[k] = True
            elif bare[0]:
                same = len(i.ops) == 2 and i.ops[0] == i.ops[1] and i.m in ('xor', 'sub')
                first[k] = not (same or (SETS.match(i.m) and not i.m.startswith('cmov')) or len(i.ops) == 1 and i.m == 'pop')
    return [first.get(k, False) for k in range(6)]


def other_arguments(vmlinux, lo, hi, n, is_global, unused=None):
    """Words when the built C function may take other arguments than its text says, else None. A function no other file
    can call may be built without a parameter nothing uses (clang does this and keeps the name): the arguments behind it
    move up one register. `rhashtable_rehash_alloc(ht, old_tbl, size)` is called as (old_tbl, size) in the lab kernel;
    the translation, written to the text, took 0x20 for a pointer and faulted (told wrongly on 31 Dec 2026, A-JUDGE2).
    The sign: the code reads fewer argument registers than the text has parameters, and those it reads are the first
    ones with no gap. (With the text's order kept, an unused first or middle parameter leaves a gap. An unused LAST one
    looks the same as a dropped one and is left out too: nothing is lost by not asking, something is by asking wrongly.)"""
    if is_global or not n or n > 6:
        return None
    r = args_read(vmlinux, lo, hi)[:n]
    k = sum(r)
    if k < n and all(r[:k]):
        if unused is not None and sorted(unused) == list(range(k, n)):
            return None      # the text itself never names its last parameters: dropped or not, no argument has moved
        return f'the text has {n} parameters, the built function reads {k} argument registers: the compiler may have dropped one (a static function), so its arguments cannot be matched'
    return None


def one(a, name, addr, start, victim, work, rustc, syms, arity, fixed, guards, where_global):
    r = dict(name=name); t0 = time.time(); src = Path(a.src)
    files = [('rust', src / f'{name}.rs')] if (src / f'{name}.rs').exists() else []
    files += [(f.name[len(name) + 1:-3], f) for f in sorted(src.glob(f'{name}.plant*.rs')) if f.name != f'{name}.plant.rs'] if a.plants else []
    files += [(f.name[len(name) + 1:-3], f) for f in sorted(src.glob(f'{name}.wrong*.rs'))]
    built, codes, inl = {}, {}, set()
    ar = arity.get(name)
    ext = T.Code(a.vmlinux, syms).extent(addr)
    shifted = other_arguments(a.vmlinux, ext[0], ext[1], len(ar['p']), name in where_global, UNUSED.get(name)) if ar and not ar.get('va') and ext else None
    for tag, f in files:
        w = work / tag; w.mkdir()
        built[tag] = E.build(a, name, f, victim[0], victim[1], w, rustc) if not shifted else (None, 'not asked: ' + shifted)
        if built[tag][0] is not None:
            blob, entry = built[tag]
            c = T.Code(a.vmlinux, syms); c.add_blob(w / 'cand.elf', victim[0], victim[0] + len(blob)); codes[tag] = c; c.inl = inl
            # The kernel keeps its stack at multiples of 8, rustc's code for this trial expects the usual 16 (it stores
            # with instructions that fault otherwise: seen on free_pgtables, a fault in the Rust's first lines only).
            # A second way in for calls that arrive on the other multiple: 16 bytes down, call, 16 up, return.
            blob += b'\x90' * (-len(blob) % 16); st = victim[0] + len(blob)
            blob += b'\x48\x83\xec\x10' + b'\xe8' + ((entry - (st + 9)) & 0xffffffff).to_bytes(4, 'little') + b'\x48\x83\xc4\x10' + b'\xc3'
            if len(blob) <= victim[1]:
                for at, text, nxt in ((st, 'sub    rsp,0x10', st + 4), (st + 4, f'call   {entry:016x}', st + 9), (st + 9, 'add    rsp,0x10', st + 13), (st + 13, 'ret', st + 14)):
                    i = T.Ins(at, text); i.next = nxt; c.table[at] = i
                c.ranges[-1] = c.main[-1] = c.blob = (victim[0], victim[0] + len(blob))
                built[tag] = (blob, entry, st)
            else:
                built[tag] = (blob[:len(built[tag][0])], entry, entry)
        for p in w.iterdir():
            p.unlink()
        w.rmdir()
    bits = E.ret_bits(files[0][1].read_text(), name) if files else 64; mask = (1 << bits) - 1
    sig = E.params(files[0][1].read_text(), name) if files else []
    code = T.Code(a.vmlinux, syms); code.add_kernel(addr, main=True); code.inl = inl
    cold = next((s[0] for s in syms if s[1] == name + '.cold'), None)
    if cold:
        code.add_kernel(cold, main=True)
    total = T.all_branches(code); cov = set()
    (work / 'initrd').write_bytes(cpio({'init': (0o100755, Path(a.init).read_bytes())}))
    sock, disk = str(work / 'gdb.sock'), work / 'snap.qcow2'
    subprocess.run(['qemu-img', 'create', '-q', '-f', 'qcow2', str(disk), '2G'], check=True)
    q = subprocess.Popen(['qemu-system-x86_64', '-enable-kvm', '-cpu', 'host', '-m', str(a.memory), '-smp', '1', '-nodefaults', '-no-reboot', '-display', 'none',
                          '-serial', f'file:{work}/serial.log', '-kernel', a.kernel, '-initrd', str(work / 'initrd'), '-append', 'console=ttyS0,115200 reboot=t panic=-1 rdinit=/init',
                          '-drive', f'if=none,id=snap,format=qcow2,file={disk}', '-S', '-gdb', f'unix:{sock},server=on,wait=off'],
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    states, thrown, kept, logs = [], {}, 0, []
    verdict = {tag: dict(states=0, told=0, first=None, by={}) for tag, _ in files}
    for tag, _ in files:
        if built[tag][0] is None:
            verdict[tag]['not_built'] = built[tag][1][:200]
    size = a.memory << 20

    def judge(g, changes, clog, ref, other, ret, sp, entry_sp, what):
        """Every built Rust from this state, against the C's log. `ref`, `other`: the memory after the C stepped and
        after the C at full speed from this same state (what differs between them is left out)."""
        lo, hi = entry_sp & ~16383, (entry_sp & ~16383) + 16384
        for tag, _ in files:
            if built[tag][0] is None:
                continue
            blob, entry, second = built[tag]
            if entry_sp % 16 == 0:
                entry = second
            v = verdict[tag]; v['states'] += 1
            for attempt in range(8):
                E.back(g)
                for ch in changes:
                    E.apply(g, ch)
                old = E.read(g, victim[0], len(blob)); E.write(g, victim[0], blob)
                g.ask('P10=' + entry.to_bytes(8, 'little').hex())
                # KVM arms a single step for the instruction pointer it knows when the step is asked for, and the new
                # pointer reaches it only afterwards: the step would not be armed and the Rust would run off at full
                # speed (seen: one "step" ended deep in an interrupt-controller write). A stop set on the entry itself
                # and one "continue" brings the new pointer to KVM without running anything.
                g.ask(f'Z1,{entry:x},1'); g.send('c'); g.recv(5); g.ask(f'z1,{entry:x},1')
                at = T.regs_of(g.ask('g'))
                if at['rip'] != entry or at['rsp'] != entry_sp:
                    raise RuntimeError(f"the Rust could not be entered cleanly: at {at['rip']:#x}, stack {at['rsp']:#x}")
                why = None
                try:
                    rlog = T.trace(g, codes[tag], guards, a.limit, a.most, keep_steps=False)
                except T.Broken as e:
                    why = dict(by='breaks', said=f'the Rust {e}, the C returned'); break
                E.write(g, victim[0], old); clear_dead_stack(g, sp)
                monitor(g, f'pmemsave 0 {size} "{work}/m5"')
                rret = rlog['ret'] & mask
                # Where the C writes a message to the kernel log, a translation may leave it out (rule 6), and the log's
                # buffers, its lock and its counters then differ rightly: from such a state all of memory cannot be
                # compared, only the return value, the calls and the function's own writes.
                said = any(e[0] == 'c' and T.QUIET.search(e[1]) for e in clog['events'])
                if said:
                    v['states_with_a_log_message'] = v.get('states_with_a_log_message', 0) + (attempt == 0)
                d = told_w(ref, work / 'm5', ref, other, clog['ret'] & mask, rret, lo, hi) if not said else dict(return_differs=(clog['ret'] & mask) != rret, bytes_differ=0, where=[])
                if d['return_differs']:
                    why = dict(by='return', said=f"the C returns {clog['ret'] & mask:#x}, the Rust {rret:#x}"); break
                clock = False
                if d['bytes_differ']:
                    # Before believing it: the C stepped once more from the same state, started a moment later. The
                    # machine's clock runs on while the debugger works (the Rust starts some milliseconds later than
                    # the C because its code has to be written in first; seen on ramfs_symlink: a time kept in steps
                    # of 4 ms came out one step later). What differs between the C now and the C a moment later is a
                    # reading of the clock and is left out as well.
                    for wait in (.03, .008, .1, .002, .3):
                        E.back(g)
                        for ch in changes:
                            E.apply(g, ch)
                        time.sleep(wait)
                        try:
                            later = T.trace(g, code, guards, a.limit, a.most, keep_steps=False)
                            clock = clock or [(e[1], e[3], e[6]) for e in later['events'] if e[0] == 'c'] != [(e[1], e[3], e[6]) for e in clog['events'] if e[0] == 'c']
                            clear_dead_stack(g, sp); monitor(g, f'pmemsave 0 {size} "{work}/m7"')
                            d2 = told_w(ref, work / 'm5', ref, work / 'm7', 0, 0, lo, hi)
                            if not d2['bytes_differ']:
                                d = d2; v['excused_by_a_later_run_of_the_c'] = v.get('excused_by_a_later_run_of_the_c', 0) + 1; break
                        except T.Broken:
                            break
                if d['bytes_differ'] and clock:
                    # The C itself gets other answers from a function it calls when it starts a moment later: it reads
                    # a clock. What the kernel keeps about time (in steps of a tick, in counters) then differs between
                    # any two runs in places no two runs of the C mark reliably: from such a state all of memory is not
                    # compared, only the return value, the calls and the function's own writes up to the clock.
                    v['states_reading_a_clock_memory_not_compared'] = v.get('states_reading_a_clock_memory_not_compared', 0) + 1
                    d = dict(d, bytes_differ=0)
                why = against_log(calls_of(clog, arity, None, lo, hi), calls_of(rlog, arity, codes[tag].blob, lo, hi))
                if d['bytes_differ']:
                    # Memory differs afterwards. The log says where it comes from, and that is what is reported: a call
                    # left out, another argument, another store. When the log shows NO difference (every store of the
                    # function itself, every call with its arguments and the order of all of it are the same), the
                    # difference was made by a called function or an interrupt given the same input: time charged to the
                    # task by a tick (wait_consider_task), the time stamp in a printed warning (__radix_tree_preload).
                    # Such a state is counted apart and shown, not held against the translation (A-JUDGE2, 31 Dec 2026).
                    mem = f"{d['bytes_differ']} bytes of memory differ afterwards"
                    if why and why['by'] is not None:
                        why = dict(why, said=why['said'] + f' ({mem})')
                    elif not why:
                        v['memory_differs_log_agrees'] = v.get('memory_differs_log_agrees', 0) + 1
                        v.setdefault('memory_differs_log_agrees_first', dict(state=what, said=mem, where=d['where'][:2]))
                        break
                if why and why['by'] is None:
                    v['states_with_a_clock'] = v.get('states_with_a_clock', 0) + 1; why = None; break
                new = {n for n in (why or {}).get('names', ()) if n in where_global and n not in inl}
                if not why or why['by'] != 'calls' or not new:
                    break
                # One side calls a public function the other has built in (the compiler's choice, or the translator's
                # own copy): that function is stepped through on both sides from now on, and both are logged again.
                inl.update(new)
                E.back(g)
                for ch in changes:
                    E.apply(g, ch)
                try:
                    clog = T.trace(g, code, guards, a.limit, a.most, keep_steps=False)
                except T.Broken as e:
                    why = dict(by='calls', said=why['said'] + f' (and stepped through {sorted(new)} the C {e})'); break
            if why:
                v['told'] += 1; v['by'][why['by']] = v['by'].get(why['by'], 0) + 1
                if v['first'] is None:
                    if a.logs:
                        # for the translator: what the judge found, with the C's log of that call (extra information;
                        # the translation is still made from the C)
                        Path(a.logs).mkdir(parents=True, exist_ok=True)
                        cl = T.text(code, clog)
                        Path(a.logs, f'{name}.{tag}.judge.txt').write_text(
                            f"Your earlier answer was run inside the booted kernel in the place of the C function, from the state of {what}, and compared with the C run from the same state.\n"
                            f"What differs: {why['said']}.\n\n"
                            "The log of the C function for that call (every conditional jump of the machine code and the way it went, every call that leaves the function with its "
                            "argument registers and result, every store to memory outside the function's own stack frame with the bytes before and after, the return value). "
                            "Your translation must do the same stores with the same values and make the same calls in the same order:\n"
                            + '\n'.join(cl[:a.show]) + (f'\n... {len(cl) - a.show} more lines' if len(cl) > a.show else '') + '\n'
                            + ('\nThe same log of your earlier answer:\n' + '\n'.join(l for l in T.text(codes[tag], rlog)[:a.show] if not l.startswith('branch')) + '\n' if why['by'] != 'breaks' else ''))
                    v['first'] = dict({k: x for k, x in why.items() if k != 'names'}, state=what, c_log=T.text(code, clog)[-a.show:],
                                      rust_log=T.text(codes[tag], rlog)[-a.show:] if why['by'] != 'breaks' else None)

    def c_again(g, changes, clog, ret, sp, to):
        """The C once more from the same state, at full speed, its memory saved to `to`. True when it agrees with
        the stepped run in the return value and all but a few places (clock readings, log time stamps)."""
        E.back(g)
        for ch in changes:
            E.apply(g, ch)
        got = E.run_to(g, ret, sp, a.limit)
        if got is None or 'fault' in got:
            return False, 'did not return at full speed'
        clear_dead_stack(g, sp); monitor(g, f'pmemsave 0 {size} "{to}"')
        return True, (got['rax'] & mask) == (clog['ret'] & mask)

    try:
        g = Stub(sock); g.ask('?')
        g.ask(f'Z1,{start:x},1'); g.send('c')
        if g.recv(60) is None:
            return dict(r, outcome='the kernel did not come up')
        g.ask(f'z1,{start:x},1'); g.ask(f'Z1,{addr:x},1'); g.send('c'); stop = g.recv(a.seconds)
        rg = g.regs() if stop and stop[:1] in 'TS' else None
        if rg is None or rg['rip'] != addr:
            return dict(r, outcome='never called by the workload')
        ncalls = 0; r['outcome'] = 'ok'; r['c_steady'] = []
        # Where the kernel only goes when something is wrong: stops there, set before the snapshot so that the snapshot
        # holds them (under KVM such a stop is a byte in the guest's memory).
        r['guards'] = sum(g.ask(f'Z0,{gad:x},1') == 'OK' for gad in guards)
        while True:
            g.ask(f'z1,{addr:x},1')
            flags = g.ask('p11')
            entry_sp = rg['rsp']; ret = int.from_bytes(g.mem(entry_sp, 8), 'little'); sp = entry_sp + 8; lo_stack = entry_sp & ~16383
            fl = int.from_bytes(bytes.fromhex(flags[:8]), 'little') & ~0x200
            g.ask('P11=' + fl.to_bytes(4, 'little').hex())
            monitor(g, 'savevm at_call')
            ncalls += 1
            try:
                E.back(g)
                log0 = T.trace(g, code, guards, a.limit, a.most)
            except T.Broken as e:
                r['outcome'] = f'the C {e} at real call {ncalls}'; break
            clear_dead_stack(g, sp); monitor(g, f'pmemsave 0 {size} "{work}/m1"')
            ok, same = c_again(g, [], log0, ret, sp, work / 'm2')
            if not ok:
                r['outcome'] = f'the C {same} at real call {ncalls}'; break
            pages = len(differing(work / 'm1', work / 'm2'))
            steady = same and pages <= a.pages
            r['c_steady'].append(steady); r.setdefault('c_pages_differ', []).append(pages)
            r.setdefault('steps', []).append(log0['n']); r['unread'] = r.get('unread', 0) + log0['unread']
            if not steady:
                r['c_differs'] = E.told_v(work / 'm1', work / 'm2', work / 'm1', work / 'm1', 0, 0)
                r['c_log_tail'] = T.text(code, log0)[-12:]
                r['outcome'] = f'the C stepped and the C at full speed differ at real call {ncalls}' + ('' if same else ' (return value)'); break
            cov |= log0['branches']; kept += 1
            if a.logs and len(logs) < a.keep_logs:
                logs.append((f'real call {ncalls}', T.text(code, log0)))
            judge(g, [], log0, work / 'm1', work / 'm2', ret, sp, entry_sp, f'real call {ncalls}')
            # states pushed from this real call
            pool = [([], [], log0)]; tried = set(); budget = a.states; t_fn = time.time() + a.budget
            progress = True
            while progress and budget > 0 and cov != total and time.time() < t_fn:
                progress = False
                for at in sorted({b[0] for b in total - cov}):
                    have = [(ch, wh, lg) for ch, wh, lg in pool if any(b[0] == at for b in lg['branches'])]
                    for changes, whats, lg in have[-2:]:
                        for what, ch in candidates(lg, at, lo_stack, entry_sp, fixed):
                            key = (tuple(map(repr, changes)), repr(ch))
                            if key in tried or budget <= 0 or time.time() > t_fn:
                                continue
                            tried.add(key); budget -= 1; r['tried'] = r.get('tried', 0) + 1
                            E.back(g); new = changes + [ch]
                            if not all(E.apply(g, c) for c in new):
                                thrown['could not be set'] = thrown.get('could not be set', 0) + 1; continue
                            try:
                                lg2 = T.trace(g, code, guards, a.limit, a.most)
                            except T.Broken as e:
                                k = str(e); thrown[k] = thrown.get(k, 0) + 1; continue
                            if not lg2['branches'] - cov:
                                continue
                            clear_dead_stack(g, sp); monitor(g, f'pmemsave 0 {size} "{work}/m4"')
                            ok, same = c_again(g, new, lg2, ret, sp, work / 'm6')
                            if not ok or not same or len(differing(work / 'm4', work / 'm6')) > a.pages:
                                k = 'the C does not agree with itself from it'; thrown[k] = thrown.get(k, 0) + 1; continue
                            cov |= lg2['branches']; kept += 1; progress = True
                            wh2 = whats + [what]; pool.append((new, wh2, lg2))
                            label = f'real call {ncalls} with ' + '; '.join(wh2)
                            if a.logs and len(logs) < a.keep_logs:
                                logs.append((label, T.text(code, lg2)))
                            judge(g, new, lg2, work / 'm4', work / 'm6', ret, sp, entry_sp, label)
                            if (at, True) in cov and (at, False) in cov:
                                break
                        if (at, True) in cov and (at, False) in cov:
                            break
            # and the plain variations of the earlier trial (other argument values, other numbers behind pointers)
            for what, ch in (E.variants(g, rg, a.vary, f"{rg['rip']}:{rg['rdi']}:{name}", sig) if a.vary else []):
                E.back(g)
                if not E.apply(g, ch):
                    continue
                r['tried'] = r.get('tried', 0) + 1
                try:
                    lg2 = T.trace(g, code, guards, a.limit, a.most, keep_steps=False)
                except T.Broken as e:
                    k = str(e); thrown[k] = thrown.get(k, 0) + 1; continue
                clear_dead_stack(g, sp); monitor(g, f'pmemsave 0 {size} "{work}/m4"')
                ok, same = c_again(g, [ch], lg2, ret, sp, work / 'm6')
                if not ok or not same or len(differing(work / 'm4', work / 'm6')) > a.pages:
                    k = 'the C does not agree with itself from it'; thrown[k] = thrown.get(k, 0) + 1; continue
                cov |= lg2['branches']; kept += 1
                judge(g, [ch], lg2, work / 'm4', work / 'm6', ret, sp, entry_sp, f'real call {ncalls} with {what}')
            if ncalls >= a.calls:
                break
            E.back(g); g.ask('P11=' + flags[:8])
            g.send('s'); g.recv(10); g.ask(f'Z1,{addr:x},1'); g.send('c'); stop = g.recv(a.seconds)
            rg = g.regs() if stop and stop[:1] in 'TS' else None
            if rg is None or rg['rip'] != addr:
                break
        r.update(real_calls=ncalls, states_kept=kept, thrown_out=thrown, branches=len(total), branches_run=len(cov),
                 stepped_through=sorted(inl), unknown=[dict(at=code.name(b[0]), text=code.table[b[0]].text.split('<')[0].strip(), never='jumped' if b[1] else 'went on') for b in sorted(total - cov)],
                 files=verdict, ret_bits=bits, secs=round(time.time() - t0, 1))
        if a.logs:
            Path(a.logs).mkdir(parents=True, exist_ok=True)
            Path(a.logs, name + '.log').write_text('\n\n'.join(f'== {name}: the C from {lab} ==\n' + '\n'.join(tx[:a.log_lines] + ([f'... {len(tx) - a.log_lines} more lines'] if len(tx) > a.log_lines else [])) for lab, tx in logs) + '\n')
        return r
    except Exception as e:
        import traceback
        q.kill(); said = (q.communicate()[0] or b'').decode('utf8', 'replace').strip()
        log = Path(work / 'serial.log'); tail = log.read_text(errors='replace')[-300:] if log.exists() else ''
        return dict(r, outcome=f'failed: {type(e).__name__}: {e}'[:300], trace=traceback.format_exc()[-600:], machine=said[-300:], serial=tail,
                    real_calls=locals().get('ncalls'), states_kept=kept, thrown_out=thrown, branches=len(total), branches_run=len(cov), files=verdict)
    finally:
        q.kill()
        if q.stdout and not q.stdout.closed:
            q.communicate()
        q.wait()
        for p in work.iterdir():
            p.unlink()


def main():
    ap = argparse.ArgumentParser()
    for n in ('kernel', 'vmlinux', 'map', 'init', 'src', 'names', 'out', 'arity', 'victim'):
        ap.add_argument('--' + n, required=True)
    ap.add_argument('--after', default='rest_init'); ap.add_argument('--memory', type=int, default=256); ap.add_argument('--logs')
    ap.add_argument('--plants', action='store_true'); ap.add_argument('--calls', type=int, default=3); ap.add_argument('--states', type=int, default=60, help='states tried at each real call')
    ap.add_argument('--seconds', type=float, default=40); ap.add_argument('--limit', type=float, default=3); ap.add_argument('--most', type=int, default=30000, help='steps of one call followed at most')
    ap.add_argument('--budget', type=float, default=240, help='seconds of pushing states at one real call'); ap.add_argument('--keep-logs', type=int, default=6); ap.add_argument('--log-lines', type=int, default=400); ap.add_argument('--vary', type=int, default=6, help='plain variations at each real call, besides the pushed states'); ap.add_argument('--show', type=int, default=40, help='lines of both logs kept with the first difference'); ap.add_argument('--pages', type=int, default=32, help='pages that may differ between two runs of the C from one state')
    a = ap.parse_args()
    lines = [l.split() for l in Path(a.map).read_text().split('\n')]
    syms = sorted((int(p[0], 16), p[2], p[1]) for p in lines if len(p) == 3 and p[1] in 'tT')
    where = {}
    for ad, n, _ in syms:
        where.setdefault(n, []).append(ad)
    one_addr = {p[2]: int(p[0], 16) for p in lines if len(p) == 3}
    i = next(k for k, s in enumerate(syms) if s[1] == a.victim)
    victim = (syms[i][0], syms[i + 1][0] - syms[i][0])
    every = {}
    for p in lines:
        if len(p) == 3 and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.]*', p[2]):
            every.setdefault(p[2], set()).add(p[0])
    a.symbols = str(Path(tempfile.mkdtemp(prefix='anvil-vm-syms.')) / 'syms.ld')
    Path(a.symbols).write_text(''.join(f'PROVIDE("{n}" = 0x{next(iter(v))});\n' for n, v in every.items() if len(v) == 1))
    rustc = json.loads((Path(a.src) / 'meta.json').read_text())['rustc'] + os.environ.get('ANVIL_VM_RUSTFLAGS', '').split()
    arity = json.loads(Path(a.arity).read_text())
    fixed = (one_addr['_text'], one_addr['__end_rodata'])
    guards = {where[n][0]: n for n in (*GUARDS, *filter(None, os.environ.get('ANVIL_VM_GUARDS', '').split(','))) if n in where}      # try_unverifiable.py adds kasan_report
    where_global = {s[1] for s in syms if s[2] == 'T'}
    if (Path(a.src) / 'unused.json').exists():
        UNUSED.update(json.loads((Path(a.src) / 'unused.json').read_text()))
    rows = []
    for name in [n for n in Path(a.names).read_text().split() if n]:
        work = Path(tempfile.mkdtemp(prefix='anvil-walk.'))
        rows.append(one(a, name, where[name][0], where[a.after][0], victim, work, rustc, syms, arity, fixed, guards, where_global)); work.rmdir()
        r = rows[-1]
        print(len(rows), r['name'], r['outcome'], '| calls', r.get('real_calls'), 'kept', r.get('states_kept'), 'thrown', sum((r.get('thrown_out') or {}).values()),
              '| branches', r.get('branches_run'), 'of', r.get('branches'), '|', ' '.join(f"{t}:{v['told']}/{v['states']}" for t, v in (r.get('files') or {}).items()), '|', r.get('secs'), 's', flush=True)
        json.dump(rows, open(a.out, 'w'), indent=1)
    # what a pass may be called, and every branch that did not run (paths.py; the owner's handoff of 31 Dec 2026, point 5)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import paths
    Path(str(a.out).rsplit('.json', 1)[0] + '.paths.txt').write_text(paths.text(rows))
    print(paths.text(rows).split('\n\n')[0])


if __name__ == '__main__':
    main()
