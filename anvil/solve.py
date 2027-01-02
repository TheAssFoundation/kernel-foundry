# SPDX-License-Identifier: GPL-2.0-only
"""Inputs found by a solver (A-KLEE1, 0.7.1; the owner's handoff of 31 December 2026, point 3, and his choice
"Build the converter").

Some functions run cleanly on no input the generators make: the first thing they do is compare a field with the one
value that lets them go on, or follow three pointers that all have to be right. A symbolic executor can find such an
input where random values never do. KLEE (https://klee-se.org, University of Illinois/NCSA licence; built for the lab
with LLVM 18) walks the paths of a program whose input is unknown and, for every path that ends, asks a solver for bytes
that lead there.

There is no conversion of its inputs: the program KLEE walks is Anvil's own test driver (worlddrv.py), compiled to LLVM
bitcode together with the units of the function, with the bytes of ONE input unknown. What KLEE prints for a path on
which the C returned is therefore an Anvil input as it stands.

What is changed in the copy of the driver KLEE sees:
  - the path ends when the function has returned (the driver's account of the call is not walked);
  - the driver's own log and hashes are empty functions (they branch on every word they print);
  - objects are exactly as long as the contract says (no guard pages: KLEE checks every access itself);
  - inline assembly, which KLEE cannot run, is replaced by LLVM code that does the same for the common instructions
    (`MODELS`: counters, bit tests, compare-and-exchange, the flags register, reads of model-specific registers answered
    from the tape as the driver's own stand-ins do) and by "any value" for the rest.

"Any value", and the stand-ins for assembly functions, are guesses. So a KLEE input is only a candidate: the ordinary
plain and sanitized runs of the unchanged C decide whether it counts (`oracle._vote`), as for every other input. The
ones that count are then varied (`spread`), because the few paths KLEE ends are no test by themselves.

Without KLEE (`home` finds none, or ANVIL_KLEE=0) nothing here runs and Anvil is as it was.
Written with AI assistance (Claude)."""
import os, random, re, struct
from pathlib import Path
from .proc import run

VERSION = 1
SECONDS, INSTRUCTIONS, TESTS = 40, 60_000_000, 300      # the count of instructions is the limit; the clock only a guard
MOST = 8192            # bytes of one input KLEE leaves unknown at most
SPREAD = (1500, 700)   # inputs for the test and held back, made from the solver's
# Functions of the driver that only write its account of a call: empty for KLEE.
BLANK = ('say', 'say_word', 'ev_open', 'ev_close', 'ev_int', 'ev_ptr', 'ev_loc', 'ev_end', 'ev_raw', 'ev_ins', 'canon', 'memory', 'tsc', 'tell', 'show',
         'fold', 'field', 'emulate', 'on_sig', 'on_show', 'main', 'rd_put', 'lsl_put', 'pf_put', 'rd_is', 'lsl_is', 'pf_is', 'rd_next', 'fixup', 'text')
# What KLEE runs itself or its small C library has.
KNOWN = {'malloc', 'free', 'calloc', 'realloc', 'exit', '_exit', 'abort', 'memcpy', 'memmove', 'memset', 'memcmp', 'strlen', 'strcmp', 'strncmp', 'memchr',
         'klee_make_symbolic', 'klee_assume', 'anvil_num', 'anvil_memset', 'anvil_memcpy'}
HEAD = '#define _GNU_SOURCE\n#include <stdint.h>\n#include <stddef.h>\nvoid klee_make_symbolic(void*,size_t,const char*);void klee_assume(uintptr_t);long klee_get_valuel(long);int klee_get_value_i32(int);void klee_define_fixed_object(void*,size_t);\n'
MAIN = r'''
__attribute__((used,noinline)) uint64_t anvil_num(void){uint64_t v;klee_make_symbolic(&v,8,"any");return v;}
__attribute__((used,noinline)) void anvil_memset(uint8_t*d,uint8_t v,uint64_t n,_Bool vol){(void)vol;for(uint64_t i=0;i<n;i++)d[i]=v;}
__attribute__((used,noinline)) void anvil_memcpy(uint8_t*d,const uint8_t*s,uint64_t n,_Bool vol){(void)vol;
  if(d<s)for(uint64_t i=0;i<n;i++)d[i]=s[i];else for(uint64_t i=n;i--;)d[i]=s[i];}
int anvil_klee_main(void){static uint8_t in[KLEE_N];klee_make_symbolic(in,KLEE_N,"in");
  klee_assume(in[KLEE_N-1]==0);      /* no end piece (ANVILGN1, ANVILIM1): the plain form of an input */
  /* KLEE's own memory (the driver's variables, the stack, the kernel's globals) lies where the sixth byte of an address
     is 0x7A (`explore`), and no byte of the input is 0x7A: bytes of the input can then only point at the test's objects,
     which lie where the test program has them. Without this KLEE "finds" inputs that point into its own stack. */
  for(int i=0;i<KLEE_N;i++)klee_assume(in[i]!=0x7A);
  run_one(in,KLEE_N,0,0);exit(0);}
'''


# KLEE's own memory, all of it at addresses 0x7A.. .. .. .. .. (see MAIN): globals, constants, stack, heap
PLACE = [f'--kdalloc-globals-start-address={0x7A0000000000}', '--kdalloc-globals-size=10', f'--kdalloc-constants-start-address={0x7A0400000000}', '--kdalloc-constants-size=10',
         f'--kdalloc-stack-start-address={0x7A0800000000}', '--kdalloc-stack-size=64', f'--kdalloc-heap-start-address={0x7A2000000000}', '--kdalloc-heap-size=512']
NEED = {'abort': 'void @abort()', **{f'llvm.{f}.i{b}': f'i{b} @llvm.{f}.i{b}(i{b}' + ('' if f == 'ctpop' else ', i1') + ')' for f in ('ctpop', 'cttz', 'ctlz') for b in (8, 16, 32, 64)}}


class Stop(Exception):
    """The solver could not be asked; the words say why (kept in the refusal)."""


def home(out=None):
    """Where KLEE lies, or None: ANVIL_KLEE (0 = off), else `klee` beside the store."""
    v = os.environ.get('ANVIL_KLEE')
    if v == '0':
        return None
    for p in (v, out and Path(out) / 'klee'):
        if p and (Path(p) / 'build3/bin/klee').exists():
            return Path(p).resolve()
    return None


def _env(K):
    return dict(os.environ, LD_LIBRARY_PATH=f'{K}/compat:{K}', KLEE_RUNTIME_LIBRARY_PATH=f'{K}/build3/runtime/lib')


# ---- LLVM text ----
_NAME = re.compile(r'@("[^"]*"|[-a-zA-Z$._][-a-zA-Z$._0-9]*)|"[^"]*"')


def prefix(ll):
    """Every symbol of a kernel unit gets `kc_`, as llvm-objcopy gives the compiled objects (oracle.Units.obj)."""
    def f(m):
        n = m.group(1)
        if n is None:
            return m.group(0)      # a text in quotes: left alone
        if n.startswith('"'):
            inner = n[1:-1]
            return '@"kc_' + (inner[3:] if inner.startswith('\\01') else inner) + '"'
        return m.group(0) if n.startswith('llvm.') else '@kc_' + n
    # the kernel's two-byte wchar_t is a note in the module that must agree with the driver's and KLEE's: nothing here uses one
    return '\n'.join(_NAME.sub(f, l) for l in ll.replace('!"wchar_size", i32 2}', '!"wchar_size", i32 4}').split('\n') if not l.startswith('module asm'))


def unhide(ll, names):
    """Private symbols the driver names (the entry, the unit's own variables) become visible, as --globalize-symbol does."""
    for n in names:
        pat = re.escape(n).replace(r'\.\*', r'\.[-\w$.]*') if n.endswith('.*') else re.escape(n)
        ll = re.sub(r'^(@(?:"kc_' + pat + r'"|kc_' + pat + r') = )(?:internal|private) ', r'\1', ll, flags=re.M)
    return ll


def split_args(s):
    out, depth, cur = [], 0, ''
    for ch in s:
        if ch in '([{<':
            depth += 1
        elif ch in ')]}>':
            depth -= 1
        if ch == ',' and depth == 0:
            out.append(cur.strip()); cur = ''
        else:
            cur += ch
    return out + ([cur.strip()] if cur.strip() else [])


def blank(ll, names):
    """The named functions with no body but a return."""
    for n in names:
        m = re.search(r'^define ([^@\n]*?)((?:void|ptr|i\d+)) @' + re.escape(n) + r'\(([^\n]*)\{$', ll, re.M)
        if not m:
            continue
        end = ll.index('\n}\n', m.end())
        rt = m.group(2)
        ll = ll[:m.end()] + '\n  ' + ('ret void' if rt == 'void' else 'ret ptr null' if rt == 'ptr' else f'ret {rt} 0') + ll[end:]
    return ll


# ---- inline assembly ----
_ATTR = re.compile(r'\b(noundef|nonnull|signext|zeroext|noalias|nocapture|readonly|writeonly|returned|inreg|immarg|align \d+|dereferenceable(?:_or_null)?\(\d+\))\s*')
_INT = re.compile(r'i(\d+)$')
NOP = {'cli', 'sti', 'pause', 'mfence', 'lfence', 'sfence', 'clflush', 'clflushopt', 'clwb', 'clac', 'stac', 'nop', 'lidt', 'lgdt', 'ltr', 'lldt', 'invlpg', 'wrmsr', 'swapgs',
       'hlt', 'wbinvd', 'invd', 'clts', 'serialize', 'prefetcht0', 'prefetchw', 'prefetchnta', 'popf', 'popfq', 'push', 'pushq', 'xsetbv', 'wrpkru', 'fninit', 'fwait',
       'fnclex', 'emms', 'vzeroupper', 'ldmxcsr', 'wrfsbase', 'wrgsbase', 'endbr64', 'int3', 'verw', 'invpcid', 'tpause', 'umwait', 'umonitor', 'monitor', 'mwait'}
PREFIX = {'lock', 'ds', 'cs', 'es', 'ss', 'notrack'}
ROOTS = ('inc', 'dec', 'neg', 'not', 'add', 'sub', 'and', 'or', 'xor', 'bts', 'btr', 'btc', 'bt', 'mov', 'tzcnt', 'bsf', 'bsr', 'lzcnt', 'popcnt', 'cmpxchg', 'xadd', 'xchg')


def instructions(t):
    """The instructions of a template that run where it stands: no comments, labels, directives or other sections (the
    replacements of ALTERNATIVE are in one: without patching, the kernel's first choice runs, as in the test program)."""
    t = t.replace('\\0A', '\n').replace('\\09', ' ').replace('\\22', '"')
    depth, out = 0, []
    for line in t.split('\n'):
        line = line.split('#')[0]
        for s in line.split(';'):
            s = s.strip()
            while True:
                m = re.match(r'(\d+|[A-Za-z_.][\w.]*):\s*', s)
                if not m:
                    break
                s = s[m.end():]
            if not s:
                continue
            if s.startswith(('.pushsection', '.section')):
                depth += 1
            elif s.startswith(('.popsection', '.previous')):
                depth -= 1
            elif s.startswith('.') or depth > 0:
                continue
            else:
                w = s.split(None, 1)
                while w and w[0] in PREFIX:
                    w = w[1].split(None, 1) if len(w) > 1 else []
                if w:
                    out.append((w[0], [o.strip() for o in split_args(w[1])] if len(w) > 1 else []))
    return out


class _Asm:
    """One call of inline assembly, taken apart: `ops[i]` is operand $i of the template."""

    def __init__(self, n, res, ret, template, cons, args, labels=()):
        self.n, self.res, self.ret, self.template, self.k, self.L = n, res, ret, template, 0, []
        fields = [f.strip() for f in ret[1:-1].split(',')] if ret.startswith('{') else [] if ret == 'void' else [ret]
        args = [self._arg(a) for a in args]
        self.ops, self.outs, labels = [], [], list(labels)
        fi = ai = 0
        for c in [c for c in split_args(cons) if not c.startswith('~')]:
            if c.startswith('!'):
                self.ops.append(dict(kind='label', label=labels.pop(0) if labels else None)); continue
            if c.startswith('=*'):
                a = args[ai]; ai += 1
                self.ops.append(dict(kind='mem', out=True, cons=c, **a))
            elif c.startswith('='):
                o = dict(kind='out', cons=c, ty=fields[fi] if fi < len(fields) else None, val=None); fi += 1
                self.ops.append(o); self.outs.append(o)
            else:
                a = args[ai] if ai < len(args) else dict(ty='i64', val='0'); ai += 1
                if 'elem' in a:
                    self.ops.append(dict(kind='mem', out=False, cons=c, **a))
                else:
                    self.ops.append(dict(kind='in', cons=c, tied=int(c) if c.isdigit() else None, **a))
        self.ok = fi == len(fields) and ai == len(args)

    @staticmethod
    def _arg(a):
        a = _ATTR.sub('', a).strip()
        m = re.match(r'(ptr(?: addrspace\(\d+\))?) elementtype\((.+?)\) (.+)$', a)
        if m:
            return dict(ty=m.group(1), elem=m.group(2), val=m.group(3))
        m = re.match(r'(ptr(?: addrspace\(\d+\))?|i\d+|\S+) (.+)$', a)
        return dict(ty=m.group(1), val=m.group(2)) if m else dict(ty='i64', val='0')

    def t(self):
        self.k += 1
        return f'%anv{self.n}.{self.k}'

    def e(self, s):
        self.L.append('  ' + s)

    def op(self, s):
        """The operand a piece of the template names (`$1`, `${1:b}`), or None."""
        m = re.fullmatch(r'\$(?:\{(\d+)(?::\w)?\}|(\d+))', s.strip())
        i = int(m.group(1) or m.group(2)) if m else None
        return self.ops[i] if i is not None and i < len(self.ops) else None

    def any(self, ty):
        """A value nobody knows, of an integer type; NULL for an address."""
        if ty.startswith('ptr'):
            return 'null'
        bits = int(_INT.match(ty).group(1))
        v = self.t(); self.e(f'{v} = call i64 @anvil_num()')
        return self.fit(v, 'i64', ty)

    def fit(self, v, a, b, signed=False):
        """v of type a as type b."""
        if a == b:
            return v
        r = self.t()
        if a.startswith('ptr') and _INT.match(b):
            self.e(f'{r} = ptrtoint {a} {v} to i64'); return self.fit(r, 'i64', b)
        if b.startswith('ptr') and _INT.match(a):
            w = self.fit(v, a, 'i64'); r = self.t(); self.e(f'{r} = inttoptr i64 {w} to {b}'); return r
        if not (_INT.match(a) and _INT.match(b)):
            raise KeyError('type ' + a + ' -> ' + b)
        x, y = int(a[1:]), int(b[1:])
        self.e(f'{r} = {"trunc" if x > y else "sext" if signed else "zext"} {a} {v} to {b}')
        return r

    def value(self, o, ty=None):
        """What an input operand holds (a memory operand is read)."""
        if o['kind'] == 'mem':
            v = self.t(); self.e(f'{v} = load {o["elem"]}, {o["ty"]} {o["val"]}'); a = o['elem']
        elif o['kind'] == 'in':
            v, a = o['val'], o['ty']
        elif o['kind'] == 'out':      # an output read by the instruction: what was tied to it
            i = self.ops.index(o)
            src = next((p for p in self.ops if p['kind'] == 'in' and p.get('tied') == i), None)
            if src is None:
                raise KeyError('output read before it is written')
            v, a = src['val'], src['ty']
        else:
            raise KeyError('label')
        return (self.fit(v, a, ty, signed=True), ty) if ty else (v, a)

    def put(self, o, v, ty):
        if o['kind'] == 'mem':
            self.e(f'store {o["elem"]} {self.fit(v, ty, o["elem"])}, {o["ty"]} {o["val"]}')
        elif o['kind'] == 'out':
            o['val'] = self.fit(v, ty, o['ty'])
        else:
            raise KeyError('written operand is an input')

    def width(self, o):
        return o.get('elem') or o['ty']

    def flag(self, v):
        """An i1 as the flag output (`={@ccX}`) of the call, if it has one."""
        f = next((o for o in self.outs if o['cons'].startswith('={@cc')), None)
        if f is not None and f['val'] is None:
            f['val'] = self.fit(v, 'i1', f['ty'])

    def zero(self, v):
        """The zero flag after an arithmetic instruction; any other flag asked for has no model."""
        f = next((o for o in self.outs if o['cons'].startswith('={@cc')), None)
        if f is not None and f['cons'] not in ('={@cce}', '={@ccz}'):
            raise KeyError('flag ' + f['cons'])
        self.flag(v)

    def finish(self, guess=False):
        """Outputs nothing wrote: the stack pointer stays, a tied one keeps its input, the rest is anybody's."""
        for i, o in enumerate(self.ops):
            if o['kind'] != 'out' or o['val'] is not None:
                continue
            src = next((p for p in self.ops if p['kind'] == 'in' and (p.get('tied') == i or (o['cons'] == '={rsp}' and p['cons'] == '{rsp}'))), None)
            o['val'] = self.fit(src['val'], src['ty'], o['ty']) if src is not None and (o['cons'] == '={rsp}' or not guess) else self.any(o['ty'])
        if not self.res:
            return self.L
        if len(self.outs) == 1:
            o = self.outs[0]
            if o['ty'].startswith('ptr'):
                self.e(f'{self.res} = getelementptr i8, {o["ty"]} {o["val"]}, i64 0')
            else:
                self.e(f'{self.res} = add {o["ty"]} {o["val"]}, 0')
        else:
            cur = 'poison'
            for i, o in enumerate(self.outs):
                nxt = self.res if i == len(self.outs) - 1 else self.t()
                self.e(f'{nxt} = insertvalue {self.ret} {cur}, {o["ty"]} {o["val"]}, {i}'); cur = nxt
        return self.L


def _bitword(a, mem, nr):
    """The 64-bit word of a bitmap that holds bit `nr`, and the bit's place in it."""
    n, _ = a.value(nr, 'i64')
    w, b, p = a.t(), a.t(), a.t()
    a.e(f'{w} = ashr i64 {n}, 6'); a.e(f'{b} = and i64 {n}, 63'); a.e(f'{p} = getelementptr i64, {mem["ty"]} {mem["val"]}, i64 {w}')
    return p, b


def _tape(a):
    v = a.t(); a.e(f'{v} = call i64 @next()')
    return v


def _halves(a, v, lo, hi):
    l, h = a.t(), a.t()
    a.e(f'{l} = and i64 {v}, 4294967295'); a.e(f'{h} = lshr i64 {v}, 32')
    for o, x in ((lo, l), (hi, h)):
        if o is not None:
            a.put(o, x, 'i64')


def _reg(a, name):
    return next((o for o in a.outs if o['cons'] in ('={' + name + '}', '={e' + name + '}', '={r' + name + '}')), None)


def model(a, tape):
    """LLVM lines for the call, or KeyError when this template has no model."""
    ins = instructions(a.template)
    if not ins:      # a barrier, or "the compiler shall not see through this value"
        return
    if 'testb' in a.template and len(ins) and ins[0][0] == 'jmp' and len([o for o in a.ops if o['kind'] == 'label']) == 2:
        raise KeyError('static_cpu_has')      # callbr: handled by the caller (branch)
    names = [m for m, _ in ins]
    m0, o0 = ins[0]
    base = next((r for r in ROOTS if m0 == r or (m0[:-1] == r and m0[-1] in 'bwlq')), m0)
    if names[:2] in (['pushf', 'pop'], ['pushfq', 'pop'], ['pushfq', 'popq'], ['pushf', 'popq']):
        v = _tape(a) if tape else a.any('i64')
        x, y = a.t(), a.t(); a.e(f'{x} = and i64 {v}, 512'); a.e(f'{y} = or i64 {x}, 2')
        a.put(a.op(ins[1][1][0]), y, 'i64'); return
    if m0 in ('rdmsr', 'rdtsc', 'rdtscp', 'rdpmc'):
        v = _tape(a) if tape else a.any('i64')
        _halves(a, v, _reg(a, 'ax'), _reg(a, 'dx'))
        for o in a.outs:      # `xor $0,$0`: no fault
            if o['val'] is None and o['cons'] in ('=r', '=&r', '={cx}', '={ecx}'):
                o['val'] = '0'
        return
    if m0 == 'cpuid':
        v, x = (_tape(a), _tape(a)) if tape else (a.any('i64'), a.any('i64'))
        _halves(a, v, _reg(a, 'ax'), _reg(a, 'bx')); _halves(a, x, _reg(a, 'cx'), _reg(a, 'dx')); return
    if m0 == 'wrmsr' or (m0 == 'mov' or base == 'mov') and any(re.match(r'%(cr|dr|fs|gs|ds|es|ss)', x) for x in o0):
        if o0 and o0[0].startswith('%') and (a.op(o0[1]) or {}).get('kind') == 'out':      # mov %cr3,$0
            a.put(a.op(o0[1]), _tape(a) if tape else a.any('i64'), 'i64')
        for o in a.outs:
            if o['val'] is None and m0 == 'wrmsr':
                o['val'] = '0'
        return
    if len(ins) > 1 and not all(n in NOP for n in names[1:]) and not (names == ['rep', 'nop']):
        raise KeyError('several instructions: ' + ' ; '.join(names)[:60])
    if m0 in NOP or names == ['rep', 'nop']:
        return
    if m0 in ('ud2', 'ud0', 'ud1'):
        a.e('call void @abort()'); return
    if m0 == 'call':
        if 'preempt_schedule' in o0[0]:
            return
        if '__sw_hweight' in o0[0]:
            src = next(o for o in a.ops if o['kind'] == 'in' and o['cons'] in ('{di}', '{rdi}', '{edi}', 'D'))
            bits = 'i32' if o0[0].endswith('32') else 'i64'
            v, _ = a.value(src, bits); r = a.t(); a.e(f'{r} = call {bits} @llvm.ctpop.{bits}({bits} {v})')
            a.put(_reg(a, 'ax'), r, bits); return
        raise KeyError('call ' + o0[0])
    if base in ('inc', 'dec', 'neg', 'not') and len(o0) == 1:
        d = a.op(o0[0]); ty = a.width(d); v, _ = a.value(d, ty); r = a.t()
        a.e({'inc': f'{r} = add {ty} {v}, 1', 'dec': f'{r} = sub {ty} {v}, 1', 'neg': f'{r} = sub {ty} 0, {v}', 'not': f'{r} = xor {ty} {v}, -1'}[base])
        a.put(d, r, ty); z = a.t(); a.e(f'{z} = icmp eq {ty} {r}, 0'); a.zero(z); return
    if base in ('add', 'sub', 'and', 'or', 'xor') and len(o0) == 2:
        s, d = a.op(o0[0]), a.op(o0[1]); ty = a.width(d)
        if s is None:
            raise KeyError('operand ' + o0[0])
        x, _ = a.value(s, ty); v, _ = a.value(d, ty); r = a.t()
        a.e(f'{r} = {base} {ty} {v}, {x}'); a.put(d, r, ty); z = a.t(); a.e(f'{z} = icmp eq {ty} {r}, 0'); a.zero(z); return
    if base in ('bt', 'bts', 'btr', 'btc') and len(o0) == 2:
        nr, mem = a.op(o0[0]), a.op(o0[1])
        if mem is None or mem['kind'] != 'mem' or nr is None:
            raise KeyError('bit test of a register')
        p, b = _bitword(a, mem, nr)
        w, s, old = a.t(), a.t(), a.t()
        a.e(f'{w} = load i64, ptr {p}') if mem['ty'] == 'ptr' else a.e(f'{w} = load i64, {mem["ty"]} {p}')
        a.e(f'{s} = lshr i64 {w}, {b}'); a.e(f'{old} = trunc i64 {s} to i1')
        if base != 'bt':
            m, r = a.t(), a.t(); a.e(f'{m} = shl i64 1, {b}')
            if base == 'btr':
                n = a.t(); a.e(f'{n} = xor i64 {m}, -1'); a.e(f'{r} = and i64 {w}, {n}')
            else:
                a.e(f'{r} = {"or" if base == "bts" else "xor"} i64 {w}, {m}')
            a.e(f'store i64 {r}, {mem["ty"]} {p}')
        a.flag(old); return
    if base == 'mov' and len(o0) == 2:
        s, d = a.op(o0[0]), a.op(o0[1])
        if s is None or d is None:
            raise KeyError('mov ' + ', '.join(o0))
        ty = a.width(d) if d['kind'] == 'mem' else d['ty']
        v, _ = a.value(s, ty); a.put(d, v, ty); return
    if base in ('tzcnt', 'bsf', 'bsr', 'lzcnt', 'popcnt') and len(o0) == 2:
        s, d = a.op(o0[0]), a.op(o0[1]); ty = d['ty']; bits = int(ty[1:])
        v, _ = a.value(s, ty); r = a.t()
        if base == 'popcnt':
            a.e(f'{r} = call {ty} @llvm.ctpop.{ty}({ty} {v})'); a.put(d, r, ty); return
        a.e(f'{r} = call {ty} @llvm.{"cttz" if base in ("tzcnt", "bsf") else "ctlz"}.{ty}({ty} {v}, i1 false)')
        if base == 'bsr':
            q = a.t(); a.e(f'{q} = sub {ty} {bits - 1}, {r}'); r = q
        if base in ('bsf', 'bsr'):      # the register keeps its value when the source is zero
            i = a.ops.index(d); tied = next((p for p in a.ops if p['kind'] == 'in' and p.get('tied') == i), None)
            if tied is not None:
                z, q = a.t(), a.t(); keep = a.fit(tied['val'], tied['ty'], ty)
                a.e(f'{z} = icmp eq {ty} {v}, 0'); a.e(f'{q} = select i1 {z}, {ty} {keep}, {ty} {r}'); r = q
        a.put(d, r, ty); return
    if base == 'cmpxchg' and len(o0) == 2:
        new, mem = a.op(o0[0]), a.op(o0[1]); ax = _reg(a, 'ax')
        if new is None or mem is None or mem['kind'] != 'mem' or ax is None or not (_INT.match(mem['elem']) or mem['elem'] == 'ptr'):
            raise KeyError('cmpxchg shape')
        ty = mem['elem']; w = 'i64' if ty == 'ptr' else ty
        raw = a.t(); a.e(f'{raw} = load {ty}, {mem["ty"]} {mem["val"]}'); cur = a.fit(raw, ty, w)
        old, _ = a.value(ax, w); nv, _ = a.value(new, w)
        eq, st = a.t(), a.t()
        a.e(f'{eq} = icmp eq {w} {cur}, {old}'); a.e(f'{st} = select i1 {eq}, {w} {nv}, {w} {cur}')
        a.e(f'store {ty} {a.fit(st, w, ty)}, {mem["ty"]} {mem["val"]}')
        ax['val'] = a.fit(cur, w, ax['ty']); a.flag(eq); return
    if base in ('xadd', 'xchg') and len(o0) == 2:
        reg, mem = a.op(o0[0]), a.op(o0[1])
        if reg is not None and reg['kind'] == 'mem':
            reg, mem = mem, reg
        if mem is None or mem['kind'] != 'mem' or reg is None or reg['kind'] != 'out' or not (_INT.match(mem['elem']) or mem['elem'] == 'ptr'):
            raise KeyError('xchg shape')
        ty = mem['elem']; w = 'i64' if ty == 'ptr' else ty
        raw = a.t(); a.e(f'{raw} = load {ty}, {mem["ty"]} {mem["val"]}'); cur = a.fit(raw, ty, w)
        nv, _ = a.value(reg, w)
        if base == 'xadd':
            x = a.t(); a.e(f'{x} = add {w} {cur}, {nv}'); nv = x
        a.e(f'store {ty} {a.fit(nv, w, ty)}, {mem["ty"]} {mem["val"]}')
        reg['val'] = a.fit(cur, w, reg['ty']); return
    raise KeyError(m0)


_CALL = re.compile(r'^  (?:(%[-\w$.]+|%"[^"]*") = )?(?:tail |notail |musttail )?(callbr|call) (void|ptr|i\d+|\{[^}]*\}) asm ((?:sideeffect |alignstack |inteldialect |unwind )*)'
                   r'"((?:[^"\\]|\\.)*)", "((?:[^"\\]|\\.)*)"\((.*)\)[^()\n]*$')
_TO = re.compile(r'^\s+to label (%[-\w$.]+|%"[^"]*") \[(.*)\]')


def assembly(ll, tape=True):
    """The text with every call of inline assembly replaced. Returns (text, how many had a model, {what had none: count})."""
    lines, out, n, modelled, none = ll.split('\n'), [], 0, 0, {}
    i = 0
    while i < len(lines):
        line = lines[i]; i += 1
        m = _CALL.match(line) if ' asm ' in line else None
        if not m:
            out.append(line); continue
        res, kind, ret, _, template, cons, args = m.groups()
        n += 1
        labels, to = [], None
        if kind == 'callbr':
            t = _TO.match(lines[i]) if i < len(lines) else None
            if not t:
                out.append(line); continue
            i += 1
            to, labels = t.group(1), re.findall(r'label (%[-\w$.]+|%"[^"]*")', t.group(2))
        a = _Asm(n, res, ret, template, cons, split_args(args), labels)
        tail = []
        try:
            if not a.ok:
                raise KeyError('operands do not fit the constraints')
            if kind == 'callbr':
                ins = instructions(template)
                tests = re.search(r'testb\s+(\$\S+?),\s*(\$\S+)\s*\n?.*?jnz\s+(\$\{\d+:l\}).*?jmp\s+(\$\{\d+:l\})', template.replace('\\0A', '\n'), re.S)
                if tests and ins and ins[0][0] == 'jmp':      # static_cpu_has(): unpatched, the feature bit is read
                    mask, where, yes, no = (a.op(x) for x in tests.groups())
                    b, c, z = a.t(), a.t(), a.t()
                    p = where['val'] if where['ty'].startswith('ptr') else a.fit(where['val'], where['ty'], 'ptr')
                    mv, _ = a.value(mask, 'i8')
                    a.e(f'{b} = load i8, ptr {p}'); a.e(f'{c} = and i8 {b}, {mv}'); a.e(f'{z} = icmp ne i8 {c}, 0')
                    tail = [f'  br i1 {z}, label {yes["label"]}, label {no["label"]}']
                elif ins and ins[0][0] in ('jmp', 'jmpq') and a.op(ins[0][1][0]) and a.op(ins[0][1][0])['kind'] == 'label':
                    tail = [f'  br label {a.op(ins[0][1][0])["label"]}']      # a static key that is on by default
                elif all(x in NOP or x in ('.byte',) for x, _ in ins) or not ins:
                    tail = [f'  br label {to}']      # a static key that is off by default: five bytes of nothing
                else:
                    raise KeyError('callbr: ' + ' ; '.join(x for x, _ in ins)[:60])
            else:
                model(a, tape)
            modelled += 1; guess = False
        except (KeyError, StopIteration, TypeError, ValueError, AttributeError) as e:
            what = ' ; '.join(x for x, _ in instructions(template))[:50] or '(empty)'
            none[what] = none.get(what, 0) + 1
            a = _Asm(n, res, ret, template, cons, split_args(args), labels); guess = True      # anybody's values
            for o in a.ops:
                if o['kind'] == 'mem' and o.get('out') and _INT.match(o['elem']):
                    a.e(f'store {o["elem"]} {a.any(o["elem"])}, {o["ty"]} {o["val"]}')
            if kind == 'callbr':
                c = a.any('i64')
                tail = [f'  switch i64 {c}, label {to} [' + ' '.join(f'i64 {k + 1}, label {l}' for k, l in enumerate(dict.fromkeys(labels))) + ']']
        out += a.finish(guess) + tail
    return '\n'.join(out), modelled, none


# ---- the program KLEE walks ----
def driver_source(src, n):
    """The driver's C for KLEE (see the head of this file). Raises Stop when the driver has another shape than expected."""
    def must(s, old, new):
        if old not in s:
            raise Stop('the driver changed shape: ' + old[:30])
        return s.replace(old, new, 1)
    # Every object lies where the test program puts it (worlddrv.py keeps the same addresses in both of its builds): an
    # input may hold an address the contract does not name, and KLEE finds inputs in which such bytes point at one of the
    # test's objects. With KLEE's own addresses those bytes meant nothing in the test program (seen 31 Dec: cpcompare).
    # The guard bytes around an object are no memory for KLEE, so it checks every access itself.
    s = must(src, 'static void balloc_at(buf_t*b,size_t cap,int shift){b->cap=cap;b->shared=0;',
             'static void balloc_at(buf_t*b,size_t cap,int shift){{size_t c=klee_get_valuel(cap);klee_assume(c==cap);cap=c;int h=klee_get_value_i32(shift);klee_assume(h==shift);shift=h;}\n'
             '  b->cap=cap;b->shared=0;{size_t all=(cap+2*GUARD+shift+15)&~(size_t)15;if(area_at+all>ROOM)exit(0);b->raw=AREA+SIDE+area_at;area_at+=all;b->base=b->raw+GUARD+shift;\n'
             '   klee_define_fixed_object(b->base,cap?cap:1);memset(b->base,0,cap);}return;')
    # The copy the driver keeps to see what changed is a loop KLEE would walk byte by byte on every path.
    s = must(s, 'memset(B[i].base,0,B[i].cap);uint8_t f=take(1);', 'if(B[i].shared)memset(B[i].base,0,B[i].cap);uint8_t f=take(1);')
    s = must(s, 'for(int i=0;i<NN;i++){was[i]=malloc(B[i].cap+1);memcpy(was[i],B[i].base,B[i].cap);}', '')
    # Decisions of the input that need no fork: filling with 0 is not filling; a pointer that is NULL or the object is one
    # value with a condition in it. The spare bytes around objects stay zero here (in the test program a filled object has
    # its own values there: one of the reasons a KLEE input is only a candidate).
    s = must(s, 'if(f)for(int k=0;k<n->nf;k++)memset(b+n->fill[k].at,f,n->fill[k].n);', 'for(int k=0;k<n->nf;k++)memset(b+n->fill[k].at,f,n->fill[k].n);')
    a0 = s.index('if(f&&(n->lead||n->room)){'); a1 = s.index('if(gv[i]){', a0)
    s = s[:a0] + s[a1:]
    s = must(s, 'setp(b,q->off,c?0:q->to==1?b+q->ref:q->to==2?OB(q->ref):(const uint8_t*)FN[q->ref]);}}',
             'setp(b,q->off,(const uint8_t*)((uintptr_t)(q->to==1?b+q->ref:q->to==2?OB(q->ref):(const uint8_t*)FN[q->ref])&-(uintptr_t)(c==0)));}}')
    # a stand-in that carries the kernel's name through an assembler line: here it simply has that name
    pat = re.compile(r'__asm__\("\.globl (kc_[\w.$]+)\\n\.set kc_[\w.$]+, (s_\d+)\\n"\);')
    pairs = pat.findall(s)
    s = pat.sub('', s)
    a = s.index('static void run_one(')
    b = s.index('tsc(0);', a)
    c = s.index('tsc(1);', b)
    s = s[:c] + 'exit(0);' + s[c + 7:]
    return HEAD + ''.join(f'#define {x} {k_}\n' for k_, x in pairs) + s + f'\n#define KLEE_N {n}\n' + MAIN


def finish(ll):
    """The linked text made runnable for KLEE. Returns (text, modelled assembly calls, {unmodelled: count})."""
    ll = '\n'.join(l for l in ll.split('\n') if not l.startswith('module asm'))
    ll = re.sub(r'@"\\01([^"]*)"', lambda m: '@' + m.group(1) if re.fullmatch(r'[-a-zA-Z$._][-a-zA-Z$._0-9]*', m.group(1)) else '@"' + m.group(1) + '"', ll)
    ll = blank(ll, BLANK)
    ll, modelled, none = assembly(ll, tape='\ndefine internal i64 @next()' in ll)
    for name, decl in NEED.items():      # what the models call
        if f'@{name}(' in ll and not re.search(r'^(?:declare|define) [^\n]*@' + re.escape(name) + r'\(', ll, re.M):
            ll += f'\ndeclare {decl}\n'
    ll = re.sub(r'@llvm\.memset\.p0\.i64\(', '@anvil_memset(', ll)
    ll = re.sub(r'@llvm\.mem(?:cpy|move)\.p0\.p0\.i64\(', '@anvil_memcpy(', ll)
    ll = re.sub(r'^declare void @anvil_mem(?:set|cpy)\(.*$', '', ll, flags=re.M)
    ll = re.sub(r'^\s*(?:tail )?call void @llvm\.(?:assume|prefetch(?:\.p\d+)?|donothing|experimental\.noalias\.scope\.decl)\(.*$', '', ll, flags=re.M)      # hints: KLEE knows none of them
    ll = re.sub(r'call ptr @llvm\.(?:return|frame)address(?:\.p0)?\(i32 \d+\)', 'getelementptr i8, ptr null, i64 0', ll)
    # a variable nobody defines (a symbol of the linker script, of an assembly file): zero
    ll = re.sub(r'^(@\S+ = )(?:external|extern_weak) ((?:dso_local |hidden |protected |thread_local(?:\(\w+\))? |local_unnamed_addr |unnamed_addr |addrspace\(\d+\) )*)(?:global|constant) (.+?)((?:, (?:align|section|!)\b.*)?)$',
                r'\1\2global \3 zeroinitializer\4', ll, flags=re.M)
    stubs, k = [], 0
    for d in re.finditer(r'^declare (.*?)@("[^"]*"|[-\w.$]+)\((.*)\)[^()\n]*$', ll, re.M):
        fn, ps = d.group(2), d.group(3)
        m = re.search(r'(ptr|void|i\d+|float|double|\{[^}]*\})\s*$', d.group(1))
        bare = fn.strip('"')
        if not m or bare.startswith(('llvm.', 'klee_')) or bare in KNOWN:
            continue
        rt = m.group(1)
        ps = ', '.join(p if p == '...' else re.match(r'(ptr(?: addrspace\(\d+\))?|\S+)', p).group(1) for p in split_args(ps))
        if rt == 'void':
            body = '  ret void'
        elif not bare.startswith('kc_'):      # the C library, for the driver's own account: not walked
            body = f'  ret {rt} ' + ('null' if rt == 'ptr' else '0' if rt.startswith('i') else 'zeroinitializer' if rt.startswith('{') else '0.0')
        elif rt == 'ptr':      # a kernel function in assembly: anybody's number, no address
            body = '  ret ptr null'
        elif rt.startswith('i'):
            body = f'  %w = call i64 @anvil_num()\n  %r = trunc i64 %w to {rt}\n  ret {rt} %r' if rt != 'i64' else '  %r = call i64 @anvil_num()\n  ret i64 %r'
        else:
            body = f'  ret {rt} ' + ('zeroinitializer' if rt.startswith('{') else '0.0')
        stubs.append((d.group(0), f'define internal {rt} @{fn}({ps}) {{\n{body}\n}}'))
    for old, new in stubs:
        ll = ll.replace(old + '\n', new + '\n', 1)
    return ll, modelled, none


def ktest(path):
    """The bytes of the object `in` in one of KLEE's test files."""
    d = Path(path).read_bytes()
    if d[:5] not in (b'KTEST', b'BOUT\n'):
        return None
    at = 5
    version, nargs = struct.unpack('>II', d[at:at + 8]); at += 8
    for _ in range(nargs):
        (n,) = struct.unpack('>I', d[at:at + 4]); at += 4 + n
    if version >= 2:
        at += 8
    (nobj,) = struct.unpack('>I', d[at:at + 4]); at += 4
    for _ in range(nobj):
        (n,) = struct.unpack('>I', d[at:at + 4]); name = d[at + 4:at + 4 + n]; at += 4 + n
        (n,) = struct.unpack('>I', d[at:at + 4]); data = d[at + 4:at + 4 + n]; at += 4 + n
        if name == b'in':
            return data
    return None


def length(c, fn_text, key):
    """How many bytes the driver reads for one input under this contract."""
    from . import vectors
    g = vectors.WorldGen(c, fn_text, key + ':solve')
    return max(len(g.vector()) for _ in range(12))


def older(text):
    """The unit's C for clang 18 (the newest LLVM that KLEE 3.2 reads), which lacks three things the kernel uses with a
    newer compiler. None changes what the code does: `__typeof_unqual__` only drops qualifiers of a type; `counted_by`
    tells the sanitizer which field holds an array's length; `__builtin_counted_by_ref` gives that field's address and is
    asked "is there one?" (no)."""
    text = text.replace(b'__typeof_unqual__', b'__typeof__')
    text = re.sub(rb'__attribute__\(\(__counted_by(?:_le|_be)?__\(\w+\)\)\)', b'', text)
    out, at, mark = [], 0, b'__builtin_counted_by_ref('
    while True:
        i = text.find(mark, at)
        if i < 0:
            break
        j, depth = i + len(mark), 1
        while depth and j < len(text):
            depth += (text[j] == 40) - (text[j] == 41); j += 1
        out += [text[at:i], b'((void *)(0 * sizeof &(', text[i + len(mark):j - 1], b')))']
        at = j
    return b''.join(out) + text[at:]


def program(c, closure, units, work, sym, n, K):
    """The linked LLVM text for KLEE at work/klee.ll. Returns (modelled assembly calls, {unmodelled: count})."""
    from .oracle import flags, generate
    work, env = Path(work), _env(K)
    clang, parts = K / 'llvm/bin/clang-18', []
    base = ['-S', '-w', '-emit-llvm', '-O0', '-Xclang', '-disable-O0-optnone', '-fno-pic', '-fno-stack-protector', '-mno-red-zone']
    (work / 'drv_klee.c').write_text(driver_source(generate(c, sym), n))
    (work / 'shim_klee.c').write_text(closure.shim_source())
    for name in ('drv_klee', 'shim_klee'):
        r = run([clang, *base, '-o', work / f'{name}.ll', work / f'{name}.c'], timeout=300, env=env, tool='clang-18')
        if not r.ok:
            raise Stop(f'clang 18 does not compile the driver: ' + next((l.split('error: ')[1] for l in r.err.split('\n') if 'error: ' in l), r.err[-120:])[:160])
        parts.append(work / f'{name}.ll')
    for k, name in enumerate(closure.names):
        mine = name == closure.rec['tu']
        text = units.text(name, 'plain', entries=[closure.rec['name']] if mine else (), expose=closure.expose if mine else None)
        src = work / f'k{k}.i'
        src.write_bytes(older(text))
        fl = [f for f in flags(units.rows[name]) if f != '-fexperimental-late-parse-attributes' and not f.startswith(('-fstrict-flex-arrays', '-fms-anonymous'))]
        r = run([clang, '-x', 'cpp-output', *base, '-fms-extensions', *fl, '-o', work / f'k{k}.raw.ll', src], timeout=600, env=env, tool='clang-18')
        src.unlink(missing_ok=True)
        if not r.ok:
            raise Stop(f'clang 18 does not compile {name}: ' + next((l.split('error: ')[1] for l in r.err.split('\n') if 'error: ' in l), r.err[-120:])[:160])
        # __builtin_constant_p and __builtin_object_size are still calls at -O0; KLEE knows neither
        r = run([K / 'llvm/bin/opt', '-S', '-passes=lower-constant-intrinsics', work / f'k{k}.raw.ll', '-o', work / f'k{k}.low.ll'], timeout=300, env=env, tool='opt-18')
        if not r.ok:
            raise Stop('opt 18 failed on ' + name)
        ll = prefix((work / f'k{k}.low.ll').read_text())
        if mine:
            from .oracle import ENTRY
            ll = unhide(ll, [ENTRY + closure.rec['name'], *((closure.expose or ('', ()))[1])])
        (work / f'k{k}.ll').write_text(ll)
        for p in (work / f'k{k}.raw.ll', work / f'k{k}.low.ll'):
            p.unlink(missing_ok=True)
        parts.append(work / f'k{k}.ll')
    r = run([K / 'llvm/bin/llvm-link', '-S', '-o', work / 'klee.raw.ll', *parts], timeout=300, env=env, tool='llvm-link-18')
    if not r.ok:
        raise Stop('the bitcode does not link: ' + (r.err.strip().split('\n')[0])[:200])
    ll, modelled, none = finish((work / 'klee.raw.ll').read_text())
    (work / 'klee.ll').write_text(ll)
    (work / 'klee.raw.ll').unlink(missing_ok=True)
    return modelled, none


def explore(work, K, n, seconds=None):
    """Run KLEE on work/klee.ll. Returns (inputs as bytes, facts about the run)."""
    from . import patience
    # the long pass (patience.py): the clock, the count of instructions and the solver's own time per question grow together
    grow = patience.factor(SECONDS) if seconds is None else 1
    seconds = patience.limit(SECONDS) if seconds is None else seconds
    work, out = Path(work), Path(work) / 'klee-out'
    if out.exists():
        import shutil
        shutil.rmtree(out)
    r = run([K / 'build3/bin/klee', '--entry-point=anvil_klee_main', '--libc=klee', f'--max-time={seconds}s', f'--max-instructions={INSTRUCTIONS * grow}', f'--max-tests={TESTS}',
             '--max-memory=3000', f'--output-dir={out}', '--external-calls=none', '--silent-klee-assume', '--max-stack-frames=512', '--search=dfs', '--search=random-path',
             '--search=nurs:covnew', f'--max-solver-time={min(60, 2 * grow)}s', '--watchdog', *PLACE, work / 'klee.ll'],
            timeout=seconds + 90, env=_env(K), tool='klee')
    info = r.err
    if patience.seconds() and seconds >= patience.seconds() and (r.timed_out or 'HaltTimer invoked' in info):
        patience.hang('solver', f'{len(list(out.glob("test*.ktest"))) if out.exists() else 0} inputs found when the clock ended', seconds)      # written down; what it found still counts
    m = re.search(r'completed paths = (\d+)', info)
    tests = sorted(out.glob('test*.ktest')) if out.exists() else []
    if not m and not tests:      # stopped by the watchdog in the middle of a question to the solver: what it wrote until then counts
        raise Stop('KLEE did not run it: ' + (re.findall(r'(?:ERROR|error): .*', info) or [info.strip()[-200:] or 'no output'])[0][:200])
    bad = {p.name.split('.')[0] for p in out.glob('test*.*') if p.suffix in ('.err', '.early') or p.name.endswith(('.err', '.early'))}
    why = {}
    for e in out.glob('*.err'):
        first = e.read_text(errors='replace').split('\n')[0].replace('Error: ', '')
        k = re.sub(r'0x[0-9a-f]+|\d+', 'N', first)[:60]
        why[k] = why.get(k, 0) + 1
    found = {}
    for p in tests:
        if p.name.split('.')[0] in bad:
            continue
        b = ktest(p)
        if b is not None:
            found.setdefault(bytes(b[:n]))
    return list(found), dict(paths=int(m.group(1)) if m else len(tests), ended=why, returned=len(found), cut=not m)


def inputs(c, closure, units, rec, work, sym, fn_text, key, K=None, seconds=None):
    """Inputs under contract `c` on which KLEE saw the C return, as bytes; and what happened, for the reports.
    Raises Stop with the reason when KLEE could not be asked."""
    K = K or home(units.cache.parent)
    if K is None:
        raise Stop('no KLEE here')
    n = min(MOST, length(c, fn_text, key))
    modelled, none = program(c, closure, units, work, sym, n, K)
    found, facts = explore(work, K, n, seconds)
    return found, dict(facts, bytes=n, assembly_modelled=modelled, assembly_guessed=none)


def spread(c, key, found, sizes=SPREAD):
    """The solver's inputs and many near them, as (inputs for the test, inputs held back). A path KLEE ended is one point;
    the test needs the neighbourhood: other answers of the called functions (the tape is the last bytes of an input),
    one to three other bytes anywhere. Which of them the C accepts is for the C to say."""
    from . import world
    rng, tape = random.Random(key + ':solved'), world.TAPE * 8
    sets = ([], [])
    for which, want in enumerate(sizes):
        seen = dict.fromkeys(found) if which == 0 else {}
        for k in range(want * 4):
            if len(seen) >= want:
                break
            b = bytearray(found[k % len(found)])
            how = rng.randrange(4)
            if how == 0 and len(b) > tape:      # every callee answers something else
                b[-tape:] = bytes(rng.randrange(256) for _ in range(tape))
            elif how == 1 and len(b) > tape:      # one callee does
                at = len(b) - tape + 8 * rng.randrange(world.TAPE)
                b[at:at + 8] = rng.choice((0, 1, 2 ** 64 - 1, 2 ** 64 - 12, 2 ** 64 - 22, rng.getrandbits(64), rng.getrandbits(8))).to_bytes(8, 'little')
            else:
                for _ in range(rng.randint(1, 3)):
                    at = rng.randrange(len(b))
                    b[at] = rng.choice((0, 1, 0xff, b[at] ^ (1 << rng.randrange(8)), (b[at] + 1) & 0xff, (b[at] - 1) & 0xff, rng.randrange(256)))
            seen.setdefault(bytes(b))
        sets[which].extend(seen)
    first = set(sets[0])
    return sets[0], [v for v in sets[1] if v not in first]
