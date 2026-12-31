#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""A-LOG2: the log of one call inside the booted lab kernel, made by stepping the unchanged machine code.

The processor is stepped one instruction at a time through the function's own code (and through the file-private
functions it calls); calls to the kernel's public functions are run at full speed to their return. Written down, in
the order it happens:
  branch   every conditional jump of the code and which way it went
  call     every call that leaves the code: the callee's name, six argument registers, what it returned
           (the second return register is kept too: a time comes back as seconds and nanoseconds)
           (calls the source does not show are calls here like any other: unlock, the preempt thunks, cleanup)
  write    every store to memory outside the function's own stack frame: address, bytes before, bytes after
           (a preempt count kept in a per-processor variable is such a store)
  return   the value in the return register
Nothing in the kernel is rebuilt or instrumented: what runs is the kernel Anvil translates from. Why not KCOV: see
results.txt (it is not in the lab kernel's build, it needs another compilation of the C, and it records block
addresses of one task only: no values, no writes).

What it does not see: a choice made without a jump (cmov, setcc, arithmetic), a store by an instruction whose operand
this parser cannot read (counted in `unread`), anything another processor or an interrupt would do in between (one
call at a time, interrupts held off).
Written with AI assistance (Claude)."""
import os, re, subprocess, time
DEBUG = bool(os.environ.get('ANVIL_TRACE_DEBUG'))

R64 = ['rax', 'rbx', 'rcx', 'rdx', 'rsi', 'rdi', 'rbp', 'rsp', 'r8', 'r9', 'r10', 'r11', 'r12', 'r13', 'r14', 'r15']
ALIAS = {}
for _r, _names in dict(rax='eax ax al', rbx='ebx bx bl', rcx='ecx cx cl', rdx='edx dx dl', rsi='esi si sil', rdi='edi di dil',
                       rbp='ebp bp bpl', rsp='esp sp spl').items():
    for _n, _b in zip(_names.split(), (32, 16, 8)):
        ALIAS[_n] = (_r, _b, 0)
    ALIAS[_r] = (_r, 64, 0)
for _h, _r in (('ah', 'rax'), ('bh', 'rbx'), ('ch', 'rcx'), ('dh', 'rdx')):
    ALIAS[_h] = (_r, 8, 8)
for _i in range(8, 16):
    for _s, _b in (('', 64), ('d', 32), ('w', 16), ('b', 8)):
        ALIAS[f'r{_i}{_s}'] = (f'r{_i}', _b, 0)
SIZES = {'BYTE': 1, 'WORD': 2, 'DWORD': 4, 'QWORD': 8, 'XMMWORD': 16, 'YMMWORD': 32, 'TBYTE': 10, 'FWORD': 6, 'OWORD': 16}
PREFIX = {'lock', 'rep', 'repz', 'repnz', 'repe', 'repne', 'notrack', 'cs', 'ds', 'es', 'ss', 'fs', 'gs', 'data16', 'addr32', 'bnd', 'rex', 'rex.W'}
# First operand is memory and still nothing is stored there.
NOWRITE = {'cmp', 'test', 'bt', 'push', 'call', 'jmp', 'nop', 'lea', 'div', 'idiv', 'mul', 'imul', 'ucomiss', 'ucomisd', 'comiss', 'comisd',
           'ptest', 'vptest', 'prefetcht0', 'prefetcht1', 'prefetcht2', 'prefetchnta', 'prefetchw', 'cmps', 'scas', 'lods', 'fld', 'fild',
           'clflush', 'clflushopt', 'clwb', 'invlpg', 'verw', 'ldmxcsr', 'fxrstor', 'xrstor', 'xrstors', 'lgdt', 'lidt', 'lldt', 'ltr',
           'vmptrld', 'vmclear', 'rdmsr', 'wrmsr', 'cmpsb', 'scasb', 'outs', 'fldcw', 'bndmov'}
NOMEM = {'lea', 'nop', 'prefetcht0', 'prefetcht1', 'prefetcht2', 'prefetchnta', 'prefetchw', 'invlpg', 'clflush', 'clflushopt', 'clwb'}
FLAGS = {'cmp', 'test', 'and', 'or', 'xor', 'sub', 'add', 'dec', 'inc', 'bt', 'bts', 'btr', 'btc', 'neg', 'shl', 'shr', 'sar', 'sal', 'adc', 'sbb',
         'cmpxchg', 'xadd', 'popcnt', 'bsf', 'bsr', 'tzcnt', 'lzcnt', 'imul', 'andn'}
MOVES = {'mov', 'movzx', 'movsx', 'movsxd', 'movabs', 'cdqe'}
QUIET = re.compile(r'printk|^_dev_(info|warn|err|notice|dbg|crit|emerg|alert)$|^dump_stack')      # log messages: a translation may leave them out (rule 6)


class Ins:
    __slots__ = ('at', 'next', 'text', 'm', 'ops', 'kind', 'target')

    def __init__(self, at, text):
        self.at, self.text, self.next = at, text, None
        words = text.split('#')[0].split()
        while words and words[0] in PREFIX and len(words) > 1:
            words = words[1:]
        self.m = words[0] if words else ''
        rest = ' '.join(words[1:])
        self.ops = [o.strip() for o in re.split(r',(?![^\[]*\])', re.sub(r'<[^>]*>', '', rest)) if o.strip()]
        m = self.m
        self.kind = ('call' if m == 'call' else 'ret' if m in ('ret', 'retq', 'iretq') else 'jmp' if m == 'jmp'
                     else 'jcc' if (m[:1] == 'j' or m in ('loop', 'loope', 'loopne')) else '')
        self.target = None
        if self.kind in ('call', 'jmp', 'jcc') and self.ops and re.fullmatch(r'[0-9a-f]{8,16}', self.ops[0]):
            self.target = int(self.ops[0], 16)


def disasm(elf, lo, hi):
    """{address: Ins} of [lo, hi), from objdump."""
    out = subprocess.run(['objdump', '-d', '-M', 'intel', '--no-show-raw-insn', '-w', f'--start-address={lo:#x}', f'--stop-address={hi:#x}', str(elf)],
                         capture_output=True, text=True).stdout
    table, last = {}, None
    for line in out.split('\n'):
        m = re.match(r'\s*([0-9a-f]+):\s+(\S.*)$', line)
        if not m:
            continue
        i = Ins(int(m.group(1), 16), m.group(2).strip())
        if last is not None:
            last.next = i.at
        table[i.at] = last = i
    if last is not None:
        last.next = hi
    return table


def regs_of(raw):
    """rax..r15, rip, eflags, gs_base from a `g` answer of QEMU's x86-64 stub."""
    v = lambda off, n=8: int.from_bytes(bytes.fromhex(raw[2 * off:2 * off + 2 * n]), 'little')
    r = {n: v(8 * i) for i, n in enumerate(R64)}
    r['rip'], r['eflags'], r['fs_base'], r['gs_base'] = v(128), v(136, 4), v(164), v(172)
    return r


def reg(r, name):
    full, bits, shift = ALIAS[name]
    return (r[full] >> shift) & ((1 << bits) - 1)


def mem_of(op, r, nxt):
    """(address, size or None) of an operand that names memory, else None."""
    if '[' not in op and not re.search(r'\b(?:cs|ds|es|ss|fs|gs):', op):
        return None
    size = next((SIZES[w] for w in op.split() if w in SIZES), None)
    seg = re.search(r'\b(cs|ds|es|ss|fs|gs):', op)
    base = r['gs_base'] if seg and seg.group(1) == 'gs' else r['fs_base'] if seg and seg.group(1) == 'fs' else 0
    inner = re.search(r'\[([^\]]*)\]', op)
    if inner:
        ea = 0
        for sign, term in re.findall(r'([+-]?)\s*([^+\-\s]+)', inner.group(1)):
            k = -1 if sign == '-' else 1
            if '*' in term:
                a, b = term.split('*')
                if a not in ALIAS:
                    a, b = b, a
                if a not in ALIAS:
                    return None
                ea += k * reg(r, a) * int(b, 0)
            elif term == 'rip':
                ea += k * nxt
            elif term in ALIAS:
                ea += k * reg(r, term)
            else:
                try:
                    ea += k * int(term, 16)
                except ValueError:
                    return None
    else:
        m = re.search(r':\s*(0x[0-9a-f]+)', op)
        if not m:
            return None
        ea = int(m.group(1), 16)
    return (base + ea) & (2 ** 64 - 1), size


class Code:
    """The code a trace steps through: the ranges of the function itself, and what is added on the way (file-private
    functions of the kernel that get called)."""
    def __init__(self, vmlinux, syms):
        self.vmlinux, self.syms = vmlinux, syms      # syms: sorted [(address, name, kind)]
        self.addrs = [s[0] for s in syms]
        self.table, self.ranges, self.main = {}, [], []
        self.inl = set()      # public functions stepped through all the same: one side has them built in, the other calls them

    def sym(self, at):
        import bisect
        i = bisect.bisect_right(self.addrs, at) - 1
        return self.syms[i] if i >= 0 else None

    def extent(self, at):
        import bisect
        i = bisect.bisect_right(self.addrs, at) - 1
        j = i + 1
        while j < len(self.syms) and self.syms[j][0] == self.syms[i][0]:
            j += 1
        return self.syms[i][0], (self.syms[j][0] if j < len(self.syms) else self.syms[i][0] + 4096)

    def add_kernel(self, at, main=False):
        lo, hi = self.extent(at)
        if hi - lo > 1 << 16:
            return False
        self.table.update(disasm(self.vmlinux, lo, hi)); self.ranges.append((lo, hi))
        if main:
            self.main.append((lo, hi))
        return True

    def add_blob(self, elf, lo, hi):
        self.table.update(disasm(elf, lo, hi)); self.ranges.append((lo, hi)); self.main.append((lo, hi)); self.blob = (lo, hi)

    def own(self, at):
        return any(lo <= at < hi for lo, hi in self.ranges)

    def in_main(self, at):
        return any(lo <= at < hi for lo, hi in self.main)

    def name(self, at):
        b = getattr(self, 'blob', None)
        if b and b[0] <= at < b[1]:
            return 'OWN'
        s = self.sym(at)
        return (s[1] if s[0] == at else f'{s[1]}+{at - s[0]:#x}') if s else hex(at)

    def private(self, at):
        """A file-private function of the kernel (stepped through, not logged as a call), by its entry address."""
        s = self.sym(at)
        return bool(s) and s[0] == at and (s[2] == 't' or s[1] in self.inl) and not s[1].startswith('__x86_') and not s[1].startswith('__pfx_')


class Broken(Exception):
    pass


def go_to(g, ret, sp, limit, guards):
    """Full speed to the return address `ret` with the stack pointer at `sp`. Registers there; Broken when the kernel
    went somewhere it only goes when something is wrong, or did not come back in time."""
    g.ask(f'Z1,{ret:x},1'); end = time.time() + limit
    try:
        g.send('c')
        while True:
            s = g.recv(max(.1, end - time.time()))
            if s is None or s[:1] not in 'TS':
                g.s.sendall(b'\x03'); g.recv(5)
                raise Broken('did not come back in time')
            r = regs_of(g.ask('g'))
            if r['rip'] == ret and r['rsp'] == sp:
                return r
            if r['rip'] in guards:
                raise Broken('went into ' + guards[r['rip']])
            if s[:3] not in ('T05', 'S05'):
                raise Broken('stopped with ' + s[:3])
            if time.time() > end:
                raise Broken('did not come back in time')
            g.send('s'); g.recv(10); g.send('c')
    finally:
        g.ask(f'z1,{ret:x},1')


def trace(g, code, guards, limit=3.0, most=60000, stack=16384, keep_steps=True):
    """Step the call the machine stands at the entry of. Returns the log:
    dict(events=[...], ret=rax, steps=[(ins, mems, regs-lite)], n=steps taken, unread=n, branches={(at, taken)})"""
    r = regs_of(g.ask('g'))
    entry_sp = r['rsp']; lo_stack = entry_sp & ~(stack - 1)
    shadow = [(int.from_bytes(g.mem(entry_sp, 8), 'little'), entry_sp + 8)]
    ev, steps, branches, unread, n = [], [], set(), 0, 0
    args = lambda r: [r[x] for x in ('rdi', 'rsi', 'rdx', 'rcx', 'r8', 'r9')]
    entry = args(r)
    t_end = time.time() + max(limit * 40, 120)
    while shadow:
        at = r['rip']
        if at in guards:
            raise Broken('went into ' + guards[at])
        ins = code.table.get(at)
        if DEBUG:
            print('   step', hex(at), ins.text if ins else '(not in the table) ' + code.name(at), 'rsp', hex(r['rsp']), 'fl', hex(r['eflags']), flush=True)
        if ins is None:
            if code.private(at) and code.add_kernel(at):
                continue
            # Outside the code that is stepped (a thunk, the end of a tail call): full speed to where it must come back.
            ret, sp = shadow[-1]
            r = go_to(g, ret, sp, limit, guards); shadow.pop()
            continue
        n += 1
        if n > most or time.time() > t_end:
            raise Broken('too long to follow')
        mems = []
        if ins.m not in NOMEM:
            for k, op in enumerate(ins.ops):
                mo = mem_of(op, r, ins.next)
                if mo is None:
                    if '[' in op:
                        unread += 1
                    continue
                ea, size = mo
                if size is None:
                    size = 8 if ins.kind in ('call', 'jmp') or ins.m in ('push', 'pop') else next((ALIAS[o][1] // 8 for o in ins.ops if o in ALIAS), None)
                if size is None:
                    unread += 1; continue
                if ins.m in ('bts', 'btr', 'btc', 'bt') and k == 0 and len(ins.ops) > 1 and ins.ops[1] in ALIAS:
                    off = reg(r, ins.ops[1]); bits = ALIAS[ins.ops[1]][1]
                    if off >> (bits - 1):
                        off -= 1 << bits
                    ea = (ea + (off >> 3)) & (2 ** 64 - 1); size = 1
                before = g.mem(ea, min(size, 32))
                mems.append((k, ea, size, before))
        sp_before = r['rsp']
        g.send('s')
        s = g.recv(10)
        if DEBUG:
            print('        stop', s, flush=True)
        if s is None or s[:1] not in 'TS':
            raise Broken('the machine did not answer a step')
        r2 = regs_of(g.ask('g'))
        if s[:3] not in ('T05', 'S05'):
            raise Broken('stopped with ' + s[:3])
        if keep_steps:
            steps.append((ins, mems, {x: r[x] for x in R64}))
        # a store?
        for k, ea, size, before in mems:
            if k == 0 and ins.m not in NOWRITE and ins.kind == '' and not (lo_stack <= ea < entry_sp):
                after = g.mem(ea, min(size, 32))
                if before is not None and after is not None:
                    ev.append(('w', ea, before.hex(), after.hex(), at))
        if ins.m in ('stos', 'movs', 'stosb', 'movsb', 'stosq', 'movsq', 'stosd', 'movsd') and not mems:
            unread += 1
        new = r2['rip']
        if ins.kind == 'jcc':
            taken = new != ins.next
            if code.in_main(at):
                branches.add((at, taken))
            ev.append(('b', at, taken))
        elif ins.kind == 'call' and new != ins.next:
            ret, sp = ins.next, sp_before
            tgt = new; nm = code.name(tgt)
            if nm.startswith('__x86_indirect_thunk_'):
                tgt = reg(r, nm[len('__x86_indirect_thunk_'):]); nm = code.name(tgt)
            if code.own(tgt) or (code.private(tgt) and code.add_kernel(tgt)):
                shadow.append((ret, sp))
                if new != tgt:      # through a thunk into code that is stepped
                    r2 = go_to(g, tgt, r2['rsp'], limit, guards)
            else:
                a = args(r)
                r3 = go_to(g, ret, sp, limit, guards)
                ev.append(('c', nm, a, r3['rax'], at, '', r3['rdx'])); r2 = r3
        elif ins.kind == 'jmp' and not code.own(new):
            tgt = new; nm = code.name(tgt)
            if nm.startswith('__x86_indirect_thunk_'):
                tgt = reg(r, nm[len('__x86_indirect_thunk_'):]); nm = code.name(tgt)
            if nm == '__x86_return_thunk':
                ret, sp = shadow[-1]
                r2 = go_to(g, ret, sp, limit, guards); shadow.pop()
            elif code.own(tgt) or (code.private(tgt) and code.add_kernel(tgt)):
                if new != tgt:      # a tail call into a file-private function: stepped on
                    r2 = go_to(g, tgt, r2['rsp'], limit, guards)
            else:
                a = args(r); ret, sp = shadow[-1]
                r3 = go_to(g, ret, sp, limit, guards); shadow.pop()
                ev.append(('c', nm, a, r3['rax'], at, 'tail', r3['rdx'])); r2 = r3
        if shadow and r2['rip'] == shadow[-1][0] and r2['rsp'] == shadow[-1][1] and ins.kind in ('ret', 'jmp'):
            shadow.pop()
        r = r2
    return dict(events=ev, ret=r['rax'], steps=steps, n=n, unread=unread, branches=branches, regs=r, entry=entry, stack=(lo_stack, entry_sp))


def all_branches(code):
    """Every conditional jump of the function's own code, both ways: {(address, taken)}."""
    out = set()
    for at, ins in code.table.items():
        if ins.kind == 'jcc' and code.in_main(at):
            out.add((at, True)); out.add((at, False))
    return out


def text(code, log, entry_sp=None):
    """The log as lines a person and a model can read."""
    lines = ['enter   with the six argument registers ' + ', '.join(hex(x) for x in log.get('entry', [])) + f"   (stack pointer {log['stack'][1]:#x}: addresses just above it are the caller's variables)"] if log.get('entry') else []
    for e in log['events']:
        if e[0] == 'b':
            ins = code.table[e[1]]
            lines.append(f"branch  {code.name(e[1])}: {ins.text.split('<')[0].strip()}  -> {'jumps' if e[2] else 'goes on'}")
        elif e[0] == 'c':
            lines.append(f"call    {e[1]}({', '.join(hex(x) for x in e[2])}) = {e[3]:#x}" + ('   [tail call]' if e[5] else ''))
        else:
            n = len(e[2]) // 2
            lines.append(f"write   [{code.name(e[1]) if e[1] >= 0xffffffff80000000 else hex(e[1])}] {n} bytes: {int.from_bytes(bytes.fromhex(e[2]), 'little'):#x} -> {int.from_bytes(bytes.fromhex(e[3]), 'little'):#x}   (at {code.name(e[4])})")
    lines.append(f"return  {log['ret']:#x}")
    return lines
