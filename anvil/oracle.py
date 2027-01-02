# SPDX-License-Identifier: GPL-2.0-only
"""The oracle is the original C, compiled from the exact preprocessed unit the
kernel build used, isolated so that one function can run in an ordinary
process.

Isolation is discovered, not assumed: the unit is compiled with every function
in its own section, linked with garbage collection, and whatever the linker
still asks for is fetched from the unit that defines it. A function whose
closure needs hardware, writable kernel state or anything else that cannot be
honest in user space is reported as such and set aside."""
import collections
import bisect
import hashlib, json, os, re, shutil, threading
from pathlib import Path
from . import census, contract as contracts, driver, vectors
from . import patience
from .engine import Unsupported, Transient
from .proc import run

# Meaning-preserving flags from the kernel command line. Code model, retpolines,
# stack protector, tracing and warning flags have no place in a user process.
KEEP = re.compile(r'^(-std=|-fshort-wchar$|-funsigned-char$|-fno-common$|-fno-strict-aliasing$|-fms-|-fno-delete-null-pointer-checks$|'
                  r'-fno-strict-overflow$|-fwrapv|-fstrict-flex-arrays|-fexperimental-late-parse-attributes$|-ffreestanding$|-fno-builtin|'
                  r'-ftrivial-auto-var-init|-mno-sse|-mno-mmx|-mno-3dnow$|-mno-avx$|-mno-80387$|-mno-fp-ret-in-387$|-m64$|-march=|-mtune=)')
BASE = ['-x', 'cpp-output', '-c', '-w', '-fno-pic', '-fno-stack-protector', '-fno-asynchronous-unwind-tables', '-ffunction-sections',
        '-fdata-sections', '-mno-red-zone', '-fcf-protection=none']
VARIANT = {
    'plain': ['-O2'],
    # -fmax-type-align=1 (0.6.8, A-MEM2): the sanitizer checks only the 8-byte cell a read begins in when the type promises
    # an alignment; `*(u32 *)p` at the last three bytes of an object ran over its end unseen, and the answer the test then
    # expected held whatever lay behind the object. With every pointer read taken as possibly unaligned both ends are checked.
    'san': ['-O1', '-fno-omit-frame-pointer', '-fsanitize=address,bounds,shift,integer-divide-by-zero,unreachable,null,return,vla-bound,bool',
            '-fno-sanitize-recover=all', '-fmax-type-align=1'],
    'fuzz': ['-O1', '-fsanitize=fuzzer-no-link'],
    'cov': ['-O1', '-fprofile-instr-generate', '-fcoverage-mapping'],
}
RUNTIME = re.compile(r'^kc_(__asan|___asan|__ubsan|__sanitizer|__llvm_prof|__llvm_cov|__sancov|__start_|__stop_|__lsan|__msan)')
# With a world, the kernel's own section markers (__start_rodata) are symbols like any other.
RUNTIME_ONLY = re.compile(r'^kc_(__asan|___asan|__ubsan|__sanitizer|__llvm_prof|__llvm_cov|__sancov|__start___(?:sancov|llvm)|__stop___(?:sancov|llvm)|__start_asan|__stop_asan|__lsan|__msan)')
# Symbols the kernel implements in assembly but whose meaning is exactly libc's.
LIBC = {'memcpy': 'void*(void*d,const void*s,unsigned long n){return memcpy(d,s,n);}',
        '__memcpy': 'void*(void*d,const void*s,unsigned long n){return memcpy(d,s,n);}',
        'memmove': 'void*(void*d,const void*s,unsigned long n){return memmove(d,s,n);}',
        '__memmove': 'void*(void*d,const void*s,unsigned long n){return memmove(d,s,n);}',
        'memset': 'void*(void*d,int c,unsigned long n){return memset(d,c,n);}',
        '__memset': 'void*(void*d,int c,unsigned long n){return memset(d,c,n);}'}
# Calls that mean "the kernel would stop here".
TRAPS = ('panic', '__fortify_panic', '__stack_chk_fail', 'fortify_panic', '__ubsan_handle_out_of_bounds', 'do_exit', '__list_add_valid_or_report')
ENTRY = '__anvil_entry_'
# The kernel announces what its inline assembly is about to touch (`kasan_check_read(addr + BIT_WORD(nr), 8)`) for its
# own sanitizer; in a kernel without KASAN the hook is empty. In the sanitized build it gets a body: a bit number
# that reaches outside the bitmap is then seen, like any other access outside an object.
HOOK = re.compile(rb'(\bbool\s+_{0,2}kasan_check_(?:read|write)\s*\(const volatile void \*p, unsigned int size\)\s*)\{\s*return true;\s*\}')
HOOK_BODY = (rb'\1{ extern void *__asan_region_is_poisoned(void *, unsigned long); '
             rb'void *at = size ? __asan_region_is_poisoned((void *)p, size) : (void *)0; '
             rb'if (at) (void)*(const volatile char *)at; return true; }')
# Code and data marked for a named section (.init.text, .data..read_mostly) share it with the rest of the file, and the linker
# keeps or drops a section as a whole. Without the mark every function and variable stands alone.
SECTION = re.compile(rb'\b(?:__section__|section)\s*\(\s*(?:"[^"\n]*"\s*)+\)')
SAN = 2      # the sanitized build of the C: 2 (0.6.8) sees reads that run over the end of an object; oracles made with 1 are outdated
VALID_SHARE, VALID_MIN = 0.5, 150
REAL_MIN = 8      # inputs from recordings (real.py) that must run cleanly
SOLVED_MIN = 24   # inputs from the solver and near them (solve.py) that must run cleanly


def flags(row):
    return [f for f in row['flags'] if KEEP.match(f)]


def give_body(text, names):
    """A trial (A-BODY1, 29 December 2026), on only with ANVIL_GIVE_BODY=1. `extern inline __attribute__((gnu_inline))` tells
    the compiler "use this text where you inline, the real body is elsewhere" (for native_save_fl: in assembly, irqflags.S),
    so the unit emits none and there is no C original to run. With the two words taken off that one function, in its
    declaration and its definition, the same text becomes an ordinary function with a body."""
    for name in names:
        text = re.sub(rb'extern\s+inline\s+__attribute__\(\(__gnu_inline__\)\)((?:[^;{}]|\n)*?\b' + re.escape(name.encode()) + rb'\s*\()', rb'\1', text)
    return text


class Units:
    """Compiled user-space objects of corpus units, cached on disk by content."""

    def __init__(self, corpus, cache):
        self.corpus, self.cache = Path(corpus).resolve(), Path(cache).resolve()
        self.cache.mkdir(parents=True, exist_ok=True)
        self.rows = {r['obj']: r for r in map(json.loads, (self.corpus / 'tu.jsonl').read_text().splitlines())}
        self.symbols = census.load_symbols(corpus)

    def text(self, name, variant, entries=(), expose=None):
        """The C text of unit `name` as `obj` compiles it for the plain build (solve.py compiles it to LLVM bitcode)."""
        tail = ''.join(f'\n__typeof__({e}) *const {ENTRY}{e} __attribute__((used)) = {e};' for e in entries) + (expose[0] if expose else '')
        text = census.load_i(self.corpus, self.rows[name]['i'])
        if variant == 'san':
            text = HOOK.sub(HOOK_BODY, text)
        if entries and os.environ.get('ANVIL_GIVE_BODY') == '1':
            text = give_body(text, entries)
        if expose:
            text = SECTION.sub(b'__unused__', text).replace(b'.pushsection .altinstr_aux,', b'.pushsection .altinstr_aux.%=,')
        return text + tail.encode()

    def obj(self, name, variant, entries=(), work=None, expose=None):
        """Object for unit `name`. `entries` are functions that must be callable from outside. `expose` = (C text to append, private
        symbols to make visible): for a function with a world (world.py)."""
        row = self.rows[name]
        tail = ''.join(f'\n__typeof__({e}) *const {ENTRY}{e} __attribute__((used)) = {e};' for e in entries)
        what = [row['i'], variant, flags(row), tail, 3 + SAN if variant == 'san' else 3]
        if expose:
            what += [*expose, 'world 3']; tail += expose[0]
        body = bool(entries) and os.environ.get('ANVIL_GIVE_BODY') == '1'
        if body:
            what.append('body 1')
        ident = hashlib.sha256(json.dumps(what).encode()).hexdigest()[:32]
        out = self.cache / f'{ident}.o'
        if out.exists():
            return out
        work = Path(work or os.environ.get('ANVIL_SCRATCH') or '/tmp')
        src = work / f'{ident}.i'
        text = census.load_i(self.corpus, row['i'])
        if variant == 'san':
            text = HOOK.sub(HOOK_BODY, text)
        if body:
            text = give_body(text, entries)
        if expose:
            text = SECTION.sub(b'__unused__', text).replace(b'.pushsection .altinstr_aux,', b'.pushsection .altinstr_aux.%=,')      # static_cpu_has(): one shared section tied all its users together
        src.write_bytes(text + tail.encode())
        raw = work / f'{ident}.raw.o'
        try:
            r = run(['clang', *BASE, *VARIANT[variant], *flags(row), '-o', raw, src], timeout=600)
            if not r.ok:
                if r.timed_out:
                    raise Transient('clang timed out on ' + name)
                raise Unsupported(f'{name} does not compile for user space ({variant}): ' + _first_error(r.err))
            # Everything from the kernel gets a prefix so nothing can collide with or silently bind to libc.
            pre = work / f'{ident}.pre.o'
            r = run(['llvm-objcopy', '--prefix-symbols=kc_', raw, pre], timeout=120)
            _need(r, 'llvm-objcopy')
            names = run(['llvm-nm', '--format=posix', pre], timeout=120)
            _need(names, 'llvm-nm')
            back = [l.split()[0] for l in names.out.splitlines() if l and (RUNTIME_ONLY if expose else RUNTIME).match(l.split()[0])]
            args = ['llvm-objcopy', *(['--wildcard'] if expose else [])]
            for s in sorted(set(back)):
                args.append(f'--redefine-sym={s}={s[3:]}')
            for e in entries:
                args.append(f'--globalize-symbol=kc_{ENTRY}{e}')
                if expose:
                    args.append(f'--weaken-symbol=kc_{ENTRY}{e}')      # the candidate's entry takes its place
            for s in (expose or ('', ()))[1]:
                args.append(f'--globalize-symbol=kc_{s}')
            tmp = self.cache / f'.{ident}.{os.getpid()}.{threading.get_ident()}.o'
            r = run([*args, pre, tmp], timeout=120)
            _need(r, 'llvm-objcopy')
            os.replace(tmp, out)
        finally:
            for p in (src, raw, work / f'{ident}.pre.o'):
                p.unlink(missing_ok=True)
        return out


def _need(r, tool):
    if not r.ok:
        raise Transient(f'{tool} failed: {r.text(300)}')


def _first_error(err):
    for line in err.splitlines():
        if 'error:' in line:
            return line.split('error:', 1)[1].strip()[:200]
    return err.strip()[-200:]


UNDEF = re.compile(r'undefined (?:hidden |protected |internal )?symbol: (\S+)')
DUP = re.compile(r'duplicate symbol: (\S+)')


# rdseed/rdrand reg; lsl reg,reg; pushf followed by the pop that always follows it in the kernel (0.7.0)
_RD = re.compile(rb'\x0f\xc7[\xf0-\xff]|\x0f\x03[\xc0-\xff]|\x9c(?:[\x58-\x5f]|\x41[\x58-\x5f]|\x8f)')
_RD_LINE = re.compile(r'^\s*([0-9a-f]+):\s+((?:[0-9a-f]{2} )+)\s*(rdseed|rdrand|lsl|pushf)[a-z]*\b', re.M)


def standin(exe):
    """RDSEED and RDRAND give a new number at every execution, so a function that uses one is never the same twice and
    the C cannot judge its translation (`rdseed_long` cost 27 model calls; A-OR1, the owner's choice of 30 December 2026).
    A process cannot make them fault, so in the linked test program, in the C and in the Rust alike, the instruction
    `0f c7 /6|/7 reg` is rewritten to `0f b9 /6|/7 reg` (ud1 with the same register byte, the same length). That one
    faults, and the driver answers it from the input as it answers rdtsc: the same number for the C and for the Rust.
    Only places the disassembler reads as that instruction are touched. Returns how many.

    0.7.0: the same for `lsl` with a register as its source (`0f 03 /r` -> ud0, `0f ff /r`): the vDSO reads the number
    of the processor it runs on that way, and the scheduler moves the test program between processors. And for `pushf`
    (`9c` -> int1, `f1`): the flags register holds what the last comparison left, which is no input of the function."""
    exe = Path(exe)
    data = exe.read_bytes()
    raw = [m.start() for m in _RD.finditer(data)]
    if not raw:
        return 0
    b = bytearray(data)
    phoff, phentsize, phnum = int.from_bytes(b[0x20:0x28], 'little'), int.from_bytes(b[0x36:0x38], 'little'), int.from_bytes(b[0x38:0x3a], 'little')
    loads = []
    for i in range(phnum):
        h = b[phoff + i * phentsize:phoff + (i + 1) * phentsize]
        if int.from_bytes(h[0:4], 'little') == 1 and int.from_bytes(h[4:8], 'little') & 1:      # loaded and executable
            loads.append((int.from_bytes(h[16:24], 'little'), int.from_bytes(h[8:16], 'little'), int.from_bytes(h[32:40], 'little')))
    at = sorted({v + off - o for off in raw for v, o, size in loads if o <= off < o + size})
    if not at:
        return 0
    # Only the functions the pattern lies in are disassembled: the whole of a sanitized program is 33 MB of text, more
    # than is read back, and the first form of this found nothing there.
    names = run(['nm', '-n', '--defined-only', str(exe)], timeout=120)
    starts = sorted({int(l.split()[0], 16) for l in names.out.splitlines() if len(l.split()) == 3 and l.split()[1] in 'tTwW'}) if names.ok else []
    spans = set()
    for a in at:
        i = bisect.bisect_right(starts, a) - 1
        if i >= 0:
            spans.add((starts[i], starts[i + 1] if i + 1 < len(starts) else a + 16))
    n = 0
    for lo, hi in sorted(spans):
        r = run(['objdump', '-d', f'--start-address={lo:#x}', f'--stop-address={hi:#x}', str(exe)], timeout=120)
        for m in _RD_LINE.finditer(r.out if r.ok else ''):
            code = bytes.fromhex(m.group(2)); va = int(m.group(1), 16)
            off = next((o + va - v for v, o, size in loads if v <= va < v + size), None)
            if m.group(3) == 'pushf':      # 9c -> f1 (int1): one byte, a trap a process is told about after it
                if off is None or code != b'\x9c' or b[off] != 0x9c:
                    continue
                b[off] = 0xf1; n += 1
                continue
            if m.group(3) == 'lsl':      # 0f 03 /r with a register as its source -> ud0 with the same register byte
                k = code.find(b'\x0f\x03')
                if k < 0 or off is None or b[off + k:off + k + 2] != b'\x0f\x03' or b[off + k + 2] < 0xc0 or len(code) != k + 3:
                    continue
                b[off + k + 1] = 0xff; n += 1
                continue
            k = code.find(b'\x0f\xc7')
            if k < 0 or off is None or b[off + k:off + k + 2] != b'\x0f\xc7' or b[off + k + 2] < 0xf0:
                continue
            b[off + k + 1] = 0xb9; n += 1
    if n:
        exe.write_bytes(bytes(b))
    return n


def link(units, objs, extra, out, work, variant, map_file=None):
    """Link driver + objects. Returns (ok, undefined symbols, raw error text)."""
    args = ['clang', '-fuse-ld=lld', '-no-pie', '-Wl,--gc-sections', '-Wl,--error-limit=0', '-Wl,-z,nostart-stop-gc', '-o', out,
            *extra, *objs]
    if variant == 'san':
        args += ['-fsanitize=address,undefined']
    if variant == 'fuzz':
        # The coverage tables name every function of a unit: they must not keep one alive that nothing calls.
        args = [a for a in args if a != '-Wl,-z,nostart-stop-gc'] + ['-fsanitize=fuzzer']
    if variant == 'cov':
        args += ['-fprofile-instr-generate']
    if map_file:
        args.append(f'-Wl,-Map={map_file}')
    r = run(args, timeout=300, cwd=work)
    undef = sorted(set(UNDEF.findall(r.err)))
    if r.ok:
        standin(Path(work) / out if not Path(out).is_absolute() else Path(out))
    return r.ok, undef, r.err


class Closure:
    """The set of units and shims one function needs to run alone."""

    def __init__(self, units, rec, work):
        self.units, self.rec, self.work = units, rec, Path(work)
        self.names = [rec['tu']]
        self.expose = None
        self.shims, self.traps = [], []

    def objects(self, variant):
        entry = [self.rec['name']]
        return [self.units.obj(n, variant, entries=entry if n == self.rec['tu'] else (), work=self.work, expose=self.expose if n == self.rec['tu'] else None) for n in self.names]

    def shim_source(self):
        L = ['#include <string.h>', '#include <stdlib.h>']
        for s in self.shims:
            sig = LIBC[s]
            ret, rest = sig.split('(', 1)
            L.append(f'{ret} kc_{s}({rest}')
        for s in self.traps:
            L.append(f'void kc_{s}(void){{__builtin_trap();}}')
        return '\n'.join(L) + '\n'

    def resolve(self, drv_c):
        """Grow the closure until the plain build links. Raises Unsupported with the reason when it cannot."""
        shim = self.work / 'shim.c'
        for _ in range(40):
            shim.write_text(self.shim_source())
            ok, undef, err = link(self.units, self.objects('plain'), [drv_c, shim], self.work / 'drv_c', self.work, 'plain',
                                  map_file=self.work / 'map.txt')
            if ok:
                return self._inspect()
            if not undef:
                dup = DUP.findall(err)
                if dup:
                    raise Unsupported('two units define ' + dup[0])
                raise Transient('link failed without a reason: ' + err[-300:])
            grew, linked = False, set(self.names)
            for u in undef:
                if not u.startswith('kc_'):
                    raise Unsupported('needs linker symbol ' + u)
                n = u[3:]
                if n in LIBC:
                    self.shims.append(n); grew = True
                elif n in TRAPS:
                    self.traps.append(n); grew = True
                else:
                    owners = [o for o in self.units.symbols.get(n, []) if o in self.units.rows]
                    if len(owners) != 1:
                        raise Unsupported(('needs ' if not owners else 'ambiguous ') + n + (' (assembly, linker script or another configuration)' if not owners else ''))
                    if owners[0] in linked:
                        raise Unsupported('needs ' + n + ', which its unit does not emit')
                    if owners[0] in self.names:      # added a moment ago for another symbol: the next link will have both
                        continue
                    if len(self.names) >= 12:
                        raise Unsupported('closure spans more than 12 units (first missing: ' + n + ')')
                    self.names.append(owners[0]); grew = True
            if not grew:
                raise Unsupported('cannot resolve ' + ', '.join(undef[:4]))
        raise Unsupported('closure did not converge')

    def _inspect(self):
        """Read the link map: which kernel functions and which writable data stayed alive."""
        text, state = [], []
        for line in (self.work / 'map.txt').read_text(errors='replace').splitlines():
            m = re.search(r'[/\s]([0-9a-f]{12,}\.o):\((\.[\w.$-]+)\)\s*$', line)
            if not m:
                continue
            sec = m.group(2)
            if sec.startswith('.text.'):
                text.append(sec[6:])
            elif not re.match(r'\s*\w+\s+\w+\s+0\s', line) and writable(sec):
                state.append(writable(sec))
        own = ENTRY + self.rec['name']
        state = [s for s in state if s != own and not s.startswith('__UNIQUE_ID')]
        if state:
            raise Unsupported('reads or writes kernel state: ' + ', '.join(sorted(set(state))[:5]))
        return sorted(set(text))


def read_lines(path):
    try:
        return Path(path).read_text(errors='replace').splitlines()
    except FileNotFoundError:
        return []


def run_driver(exe, vec, out, n, timeout=None, env=None, patient=True):
    """`patient=False`: a damaged copy of the Rust (a copy that loops is told by that, it is not the function's own code)."""
    import time as _t
    limit = patience.limit(timeout or 60) if patient else timeout or 60
    t0 = _t.time(); r = run([exe, vec, out], timeout=limit, env=env)
    lines = read_lines(out)
    if r.timed_out and patient and patience.seconds() and limit >= patience.seconds():
        name = Path(str(exe)).name
        step = 'sanitized C' if name == 'drv_san' else 'C test program' if name.startswith('drv_c') else 'Rust test program'
        said = patience.hang(step, f'input {len(lines) + 1} of {n} ({Path(str(vec)).name})', _t.time() - t0)
        if step != 'Rust test program':      # a translation that loops is the translation's doing, judged as ever; the C that loops has no answer to give
            raise Unsupported(f'{said} (input {len(lines) + 1} of {n}, {limit} s)')
    if r.timed_out or len(lines) != n:
        # A wedged driver is the candidate's doing; pad so the caller sees which vectors never answered.
        lines = (lines + ['!lost'] * n)[:n]
    return lines


# Without the last option locals live on a second stack, and `f(&local)` looks like a pointer to nowhere.
SAN_ENV = dict(os.environ, ASAN_OPTIONS='abort_on_error=1:detect_leaks=0:allocator_may_return_null=1:handle_segv=0:handle_abort=0:symbolize=0:print_summary=0:detect_stack_use_after_return=0',
               UBSAN_OPTIONS='halt_on_error=1:abort_on_error=1:print_stacktrace=0')


def expected(plain, san):
    """Merge the two C runs into what a correct translation must print. '~' marks inputs outside the function's contract."""
    out = []
    for p, s in zip(plain, san):
        if s.startswith('!'):
            out.append('!trap' if s == '!bug' and p == '!bug' else '~')   # ud2 is BUG(): defined behaviour, the kernel stops
        elif p != s or '!wrote-outside' in p or '!const-written' in p or p.startswith('outside') or '!ptr-outside' in p:
            out.append('~')    # unstable, out of bounds, or a pointer into memory the harness cannot name
        else:
            out.append(p)
    return out


def struck(plain, san):
    """Why inputs do not count, in words, most frequent first: [(reason, how many)]. For the reports (0.7.1)."""
    n = {}
    for p, s in zip(plain, san):
        if s.startswith('!'):
            if s == '!bug' and p == '!bug':
                continue
            why = 'the C reaches BUG()' if '!bug' in (p, s) else 'the C does not return in time' if '!sig 14' in (p, s) else \
                'the C stops, also unsanitized (' + p.split(' calls=')[0] + ')' if p.startswith('!') else 'the sanitizer stops the C (a read or write outside an object, or undefined behaviour)'
        elif '!wrote-outside' in p or '!const-written' in p:
            why = 'the C writes outside its objects or into a constant'
        elif p.startswith('outside') or '!ptr-outside' in p:
            why = 'the answer holds an address the test cannot name'
        elif p != s:
            a, b = p.split(' calls=')[0] != s.split(' calls=')[0], ' mem=' in p and p.split(' mem=')[1].split()[0] != s.split(' mem=')[-1].split()[0]
            why = 'the plain and the sanitized C differ in ' + ('the return value' if a else 'what they wrote to memory (addresses of code or data that differ between the two builds)' if b else 'their calls')
        else:
            continue
        n[why] = n.get(why, 0) + 1
    return sorted(n.items(), key=lambda kv: -kv[1])


def generate(c, sym):
    """The driver source for a contract of either kind."""
    if c.get('world'):
        from . import worlddrv
        return worlddrv.generate(c, sym)
    return driver.generate(c, sym)


def linkflags(c):
    """A world compares pointers with the addresses of the program: they must not look like ordinary small numbers."""
    wk = c.get('walked') or {}
    placed = wk.get('placed') or {}      # 0.7.4: kernel variables at the same address in every build
    # With user memory that faults the driver reads the exception table (worlddrv.py, ex_fix). Naming the table keeps every
    # entry of the unit in the program, and with it code the function never reaches, which names things nobody defines:
    # those stay unresolved (the link without the table, made first in `_world`, has shown that the reachable code is whole).
    user = ['-Wl,--unresolved-symbols=ignore-all'] if wk.get('user') else []
    return (['-Wl,--image-base=0x5a5a0000'] if c.get('world') else []) + [f'-Wl,--defsym=kc_{s}={a:#x}' for s, a in sorted(placed.items())] + user


def build(rec, units, work, fn_text, key=None, layouts=None):
    """Build and validate the oracle for one function: alone if that is possible, otherwise with a world of its own."""
    patience.about(key or rec['key'])
    try:
        o = build_alone(rec, units, work, fn_text, key, layouts)
    except Unsupported:
        for p in Path(work).glob('*'):
            p.unlink(missing_ok=True) if p.is_file() else None
        o = build_world(rec, units, work, fn_text, key)
    o = widened(o, rec, units, work, fn_text, key)
    if patience.seconds():
        o['stats']['patient'] = patience.seconds()      # the limits this test was made under, stored with it
    return o


def thin(o):
    """A thin test (A-THIN1, 0.6.9): the C gives ONE answer on the inputs that count, and more than a tenth of the inputs
    were struck. The usual cause: the function walks a table until an empty entry and the test hands it one entry, so
    every input whose entry is not the empty one runs past the object and is struck; what is left says "first entry
    empty, return NULL" and nothing about the walk."""
    ex = o.get('tune_expected') or []
    ok = [e for e in ex if e != '~']
    return bool(ex) and len(set(ok)) <= 1 and (len(ex) - len(ok)) * 10 > len(ex)


def widened(o, rec, units, work, fn_text, key=None):
    """`o`, or in its place the oracle under the contract with spare bytes around every object (world.roomy: zero in six
    inputs of ten, so a table gets further entries and an empty one to stop at), when `o` is thin and the C gives more
    different answers there, or as many on a tenth more inputs that count (the walk runs instead of being struck). Until 0.6.8 that contract was only tried when NO input ran cleanly. ANVIL_THIN=0: as before."""
    if os.environ.get('ANVIL_THIN', '1') == '0' or not thin(o) or '+room' in o['contract'].get('variant', '') or o['contract'].get('real'):
        return o
    sub = Path(work) / 'room'
    try:
        r = build_world(rec, units, sub, fn_text, key, only_room=True)
    except Unsupported:
        return o
    finally:
        shutil.rmtree(sub, ignore_errors=True)
    more = r['stats']['distinct_outputs'] - o['stats']['distinct_outputs']
    if more < 0 or (more == 0 and (r['stats']['tune_valid'] - o['stats']['tune_valid']) * 10 <= o['stats']['tune']):
        return o      # neither more answers nor a tenth more inputs that count: the oracle stays as it was
    r['stats']['widened_from'] = dict(variant=o['contract'].get('variant', ''), valid=o['stats']['tune_valid'], of=o['stats']['tune'], distinct=o['stats']['distinct_outputs'])
    return r


def library(units, name, work):
    """Units that make `name` available for real, if it is a self-contained helper of lib/ (bit search, strings, sorting);
    None otherwise. Such a call need not be a recorded one."""
    known = units.__dict__.setdefault('_library', {})
    if name in known:
        return known[name]
    known[name] = None
    owners = [o for o in units.symbols.get(name, []) if o in units.rows]
    if len(owners) != 1 or not units.rows[owners[0]]['source'].startswith(('lib/', 'arch/x86/lib/')):
        return None
    d = Path(work) / 'lib'; d.mkdir(exist_ok=True)
    (d / 'main.c').write_text(f'extern char kc_{name}[];int main(void){{return (int)(long)kc_{name};}}\n')
    cl = Closure(units, dict(tu=owners[0], name=name), d)
    cl.objects = lambda variant: [units.obj(n, variant, work=d) for n in cl.names]
    try:
        cl.resolve(d / 'main.c')
    except Unsupported:
        return None
    if len(cl.names) <= 3:
        known[name] = (tuple(cl.names), tuple(cl.shims), tuple(cl.traps))
    return known[name]


class _Impure(Exception):
    """A library unit that was linked for a harmless helper brought state or needs of its own."""


NO_INPUTS = 'no input contract under which the C runs cleanly'


def build_world(rec, units, work, fn_text, key=None, facts=None, only_room=False):
    """`facts`: whether and when the contracts `+facts` are tried (facts.py: stand-ins for functions of other files answer,
    in two inputs of three, only what the function they stand for can return by its own code).

    'off' is the default: measured on 30 December 2026 they gave no set-aside function an input (none of 30 sampled,
    none of the 14 that call something with a rule) and, tried first on 13 verified ones, changed no verdict and made
    the C give fewer distinct answers for 11 of them (a stand-in that answers anything tests more of a translation
    than one that answers 0 or -EINVAL): evidence/anvil-facts/results.txt.
    'last' (ANVIL_FACTS=last): after every contract without that knowledge and before recordings, so no stored oracle
    changes; `anvil facts trial` runs so. 'first' (ANVIL_FACTS=first): before the others; `anvil facts tests` measures so."""
    from . import real, world
    work = Path(work); work.mkdir(parents=True, exist_ok=True)
    reach = world.Reach(units.corpus, units.rows[rec['tu']], rec)
    facts = facts or {'0': 'off', '': 'off', '1': 'last'}.get(os.environ.get('ANVIL_FACTS', '0'), os.environ.get('ANVIL_FACTS', '0'))

    def attempt(deep, recorded=None, room=False, narrowed=False, solved=False, known=False, walked=False):
        try:
            return _world(rec, units, work, fn_text, key, reach, True, deep, recorded, room, narrowed, solved, known, walked)
        except _Impure:
            return _world(rec, units, work, fn_text, key, reach, False, deep, recorded, room, narrowed, solved, known, walked)      # then those calls are recorded ones too

    def ruled():
        """An oracle under a contract `+facts`, or (None, the last "no input" refusal)."""
        last = None
        for deep, room in ((False, False), (True, False), (False, True), (True, True)):
            try:
                return attempt(deep, room=room, narrowed=True), None
            except _NoRule:
                break      # no called function has a rule: the other shapes call the same functions
            except Unsupported as e:
                if not str(e).startswith(NO_INPUTS):
                    break      # it does not link or cannot be expressed: the contracts without facts say why
                last = e
        return None, last
    if only_room:      # A-THIN1 (widened): the caller has an oracle already and asks whether spare bytes test more
        last = Unsupported(NO_INPUTS)
        for deep in (False, True):
            try:
                return attempt(deep, room=True)
            except Unsupported as e:
                last = e
        raise last
    if facts == 'first':
        o, _ = ruled()
        if o:
            return o
    try:
        return attempt(False)
    except Unsupported as e:
        if not str(e).startswith(NO_INPUTS):
            raise
        none = e
    last = none
    for deep, room in ((True, False), (False, True), (True, True)):      # room: spare bytes around every object (world.py, roomy)
        try:
            return attempt(deep, room=room)
        except Unsupported as e:
            last = e if str(e).startswith(NO_INPUTS) else last
    # 0.7.1 (smatch.py): no generated input ran. Once more with the values callers really pass (a checker's reading of the
    # build: hints) in the integers and fields the contract names; everything else stays generated.
    for deep, room in ((False, False), (False, True), (True, False)):
        try:
            return attempt(deep, room=room, known=True)
        except Unsupported as e:
            if not str(e).startswith(NO_INPUTS):
                break
            if str(e) == NO_INPUTS:
                break      # the function has no such values: the other shapes have none either
    # 0.6.7 (facts.py), only when asked for: the same contracts once more, with stand-ins that know what the function they
    # stand for can return (never NULL where it returns an address, only the error numbers it has).
    if facts == 'last':
        o, e = ruled()
        if o:
            return o
        last = e or last
    # No generated input runs cleanly. If the function was recorded in a booted kernel (real.py), those are its inputs.
    got = real.load(units.cache.parent, key or rec['key'])
    if got:
        try:
            return attempt(False, got)
        except Unsupported as e:
            if not str(e).startswith(NO_INPUTS):
                raise
            last = e
    # 0.7.1 (solve.py): a solver walks the paths of the driver and the C and gives the bytes of an input for each path on
    # which the C returns. Only where KLEE is installed; the inputs count only if the ordinary runs accept them.
    from . import solve, walked
    for room in (False, True) if solve.home(units.cache.parent) is not None else ():
        try:
            return attempt(False, room=room, solved=True)
        except Unsupported as e:
            if not str(e).startswith(NO_INPUTS):
                break
            last = e if 'solver' in str(e) or 'solver' not in str(last) else last
    # 0.7.4 (walked.py, the owner's line walker): everything else gave no input. The C is run on nothing and whatever a
    # line looked at is set to something else until every place has run; the report of that is one more contract and its
    # inputs. Tried last and only added: which of the inputs count is for the plain and the sanitized C to say, as ever.
    if walked.on():
        try:
            return attempt(False, walked=True)
        except Unsupported as e:
            if str(e).startswith(NO_INPUTS) and 'walk' in str(e):
                last = e if str(last) == NO_INPUTS else _both(last, e)
    raise last


def _both(last, e):
    """The refusal that was there, with what the walk said after it (and the first one's counts of struck inputs kept)."""
    both = Unsupported(str(last) + '; ' + str(e)[len(NO_INPUTS) + 2:-1] if str(last).startswith(NO_INPUTS) else str(last))
    both.struck = getattr(last, 'struck', None) or getattr(e, 'struck', None)
    return both


class _NoRule(Exception):
    """No function this one calls in another file has a rule for its answers (facts.narrow): nothing new to try."""


def _world(rec, units, work, fn_text, key, reach, libraries, deep=False, recorded=None, room=False, narrowed=False, solved=False, known=False, walked=False):
    from . import world
    closure = Closure(units, rec, work)
    closure.expose = world.exposed(reach)
    names = run(['llvm-nm', '--format=posix', '--defined-only', closure.objects('plain')[0]], timeout=120)
    _need(names, 'llvm-nm')
    present = {l.split()[0][3:] for l in names.out.splitlines() if l.startswith('kc_')}
    keep = sorted(n for n in reach.vars if n in present and (n in reach.own or '.' in n))
    main = work / 'probe.c'
    main.write_text(f'extern void*const kc_{ENTRY}{rec["name"]};\n' + ''.join(f'extern char v{i}[] __asm__("kc_{n}");\n' for i, n in enumerate(keep)) +
                    f'void*volatile sink;int main(void){{sink=kc_{ENTRY}{rec["name"]};' + ''.join(f'sink=v{i};' for i in range(len(keep))) + 'return 0;}\n')
    missing = set()
    for variant in ('plain', 'san'):
        for _ in range(8):
            (work / 'shim.c').write_text(closure.shim_source())
            ok, undef, err = link(units, closure.objects(variant), [main, work / 'shim.c'], work / 'probe', work, variant, map_file=work / 'map.txt')
            if not ok and not undef:
                raise Unsupported('does not link: ' + (_first_error(err) if DUP.search(err) or 'error' in err else err[-200:]))
            grew = False
            for u in undef:
                if not u.startswith('kc_'):
                    raise Unsupported('needs linker symbol ' + u)
                n = u[3:]
                lib = None if not libraries or n in missing or n in LIBC or n in TRAPS or n in world.ASM else library(units, n, work)
                if n in LIBC:
                    closure.shims.append(n) if n not in closure.shims else None; grew = True
                elif n in TRAPS:
                    closure.traps.append(n) if n not in closure.traps else None; grew = True
                elif lib and rec['tu'] not in lib[0]:
                    for have, more in zip((closure.names, closure.shims, closure.traps), lib):
                        have += [m for m in more if m not in have]
                    grew = True
                else:
                    missing.add(n)
            if not grew:
                break
    (work / 'shim.c').write_text(closure.shim_source())
    # a library unit that came in for another symbol brings this one along
    missing = {n for n in missing if not set(units.symbols.get(n, [])) & set(closure.names[1:])}
    if len(closure.names) > 1 and any(n not in reach.decls and n not in world.ASM and n not in world.THUNK for n in missing):
        raise _Impure()
    cands = world.candidates(rec, reach, sorted(missing), present, deep)
    if room:
        cands = [r for r in map(world.roomy, cands) if r]
        if not cands:
            raise Unsupported(NO_INPUTS)
    if narrowed:
        from . import facts
        cands = [n for n in (facts.narrow(units.corpus, c, rec['file']) for c in cands) if n]
        if not cands:
            raise _NoRule()
    # 0.7.1 (smatch.py): the values a checker saw callers pass, for the integers and fields the contract names. They add
    # inputs to every contract (`_vote`); with `known` they are a contract of their own, for a function nothing else ran on.
    from . import smatch
    row = smatch.load(units.corpus).get(key or rec['key'])
    if row:
        cands = [dict(c, known=h) if h else c for c, h in ((c, smatch.hints(c, rec, row)) for c in cands)]
    if known:
        cands = [dict(c, variant=c['variant'] + '+known') for c in cands if c.get('known')][:2]
        if not cands:
            raise Unsupported(NO_INPUTS)
    modelled = {g['sym'] for g in cands[0]['world']['globals']} | {k['sym'] for k in cands[0]['world']['consts']}
    sym = 'kc_' + ENTRY + rec['name']
    (work / 'drv.c').write_text(generate(cands[0], sym))
    ok, undef, err = link(units, closure.objects('plain'), [*linkflags(cands[0]), work / 'drv.c', work / 'shim.c'], work / 'drv_c', work, 'plain', map_file=work / 'map.txt')
    if not ok:
        raise Unsupported('world does not link: ' + (', '.join(undef[:4]) or _first_error(err)))
    live, state = live_sections(work / 'map.txt')
    hidden = sorted(s for s in state if s not in modelled and not s.startswith(('.', '__UNIQUE_ID', '__anvil_', '__key', '__SCK__')) and '.__key' not in s)
    if hidden and len(closure.names) > 1:
        raise _Impure()
    if hidden:      # a variable the syntax tree did not show: its changes would go unseen
        raise Unsupported('state it does not name: ' + ', '.join(hidden[:4]))
    if recorded:      # no generated input ran cleanly, but the function was recorded in a booted kernel (real.py)
        from . import real
        images = real.images(cands[0], recorded)
        if not images:
            raise Unsupported(NO_INPUTS + ' (its recording no longer fits the objects)')
        c = dict(cands[0], variant='world+real', mood='calm', real=len(images))
        return _vote([c], closure, live, rec, units, work, fn_text, key or rec['key'], sym, vectors.real(c, fn_text, key or rec['key'], images))
    if solved:      # no generated input ran cleanly and nothing was recorded: a solver looks for the paths (solve.py)
        from . import solve
        try:
            found, facts = solve.inputs(cands[0], closure, units, rec, work, sym, fn_text, key or rec['key'])
        except solve.Stop as e:
            raise Unsupported(NO_INPUTS + f' (the solver could not be asked: {e})')
        if not found:
            ended = ', '.join(f'{n} x {k}' for k, n in sorted(facts['ended'].items(), key=lambda kv: -kv[1])[:3])
            raise Unsupported(NO_INPUTS + f" (the solver walked {facts['paths']} paths and the C returned on none" + (f': {ended}' if ended else '') + ')')
        c = dict(cands[0], variant=cands[0]['variant'] + '+solved', solved=len(found))
        try:
            o = _vote([c], closure, live, rec, units, work, fn_text, key or rec['key'], sym, solve.spread(c, key or rec['key'], found))
        except Unsupported as e:
            if str(e).startswith(NO_INPUTS):
                why = '; '.join(f'{n} x {k}' for k, n in (getattr(e, 'struck', None) or [])[:2])
                raise Unsupported(NO_INPUTS + f" (the solver gave {len(found)} inputs; the C itself accepts too few of them and of those near them" + (': ' + why if why else '') + ')')
            raise
        o['stats']['solver'] = dict(inputs=len(found), paths=facts['paths'], assembly_guessed=sum(facts['assembly_guessed'].values()))
        return o
    if walked:      # nothing else gave an input: the C is walked line by line and its log is the manual (walked.py)
        from . import walked as walker
        try:
            c, given, facts = walker.inputs(cands[0], units, rec, work)
        except walker.Stop as e:
            raise Unsupported(NO_INPUTS + f' (the walk could not be made: {e})')
        said = f"the walk ran {facts['reached']} of {facts['places']} places" + (f" and ended on: {facts['ended']}" if facts.get('ended') else '')
        try:
            o = _vote([c], closure, live, rec, units, work, fn_text, key or rec['key'], sym, given)
        except Unsupported as e:
            if str(e).startswith(NO_INPUTS):
                why = '; '.join(f'{n} x {k}' for k, n in (getattr(e, 'struck', None) or [])[:2])
                x = Unsupported(NO_INPUTS + f' ({said}; the C itself accepts too few of the inputs made from it' + (': ' + why if why else '') + ')')
                x.struck = getattr(e, 'struck', None)
                raise x
            raise Unsupported(f'{e} (with the objects of the walk)')
        except Transient as e:      # the walk's own test program: a fault in it is a reason this tier gave nothing, not one to come back for
            if 'does not link' not in str(e):
                raise
            raise Unsupported(NO_INPUTS + f" ({said}; the test program made from it does not build: {' '.join(str(e).split())[:300]})")
        o['stats']['walked'] = dict(places=facts['places'], reached=facts['reached'], runs=facts['runs'], seconds=facts['seconds'],
                                    **{k: facts[k] for k in ('ended', 'limit', 'never_ended', 'again') if k in facts})
        return o
    return _vote(cands, closure, live, rec, units, work, fn_text, key or rec['key'], sym)


def writable(sec):
    """The kernel variable in a section of writable data, or what kind of data it is where the kernel names the section
    itself: per-CPU (`.data` on one processor), boot-time, fixed after boot. '' for code and constants."""
    if sec.startswith('.data.rel.ro'):
        return ''
    if sec in ('.data', '.bss'):
        return 'per-CPU data'
    if sec.startswith(('.init.data', '.init.bss', '.ref.data', '.data..ro_after_init', '.exit.data', '.meminit.data', '.cpuinit.data')):
        return sec[1:] + ' data'
    return sec.split('.', 2)[2] if sec.startswith(('.data.', '.bss.')) else ''


def live_sections(path):
    """(functions, writable data) of the kernel that the link kept."""
    text, state = set(), set()
    for line in Path(path).read_text(errors='replace').splitlines():
        m = re.search(r'[/\s]([0-9a-f]{12,}\.o):\((\.[\w.$-]+)\)\s*$', line)
        if m and m.group(2).startswith('.text.'):
            text.add(m.group(2)[6:])
        elif m and not re.match(r'\s*\w+\s+\w+\s+0\s', line) and writable(m.group(2)):
            state.add(writable(m.group(2)))
    return sorted(text), state


def build_alone(rec, units, work, fn_text, key=None, layouts=None):
    """The function called on its arguments, with everything it calls linked in. Returns a dict that fully describes how to check a candidate."""
    work = Path(work); work.mkdir(parents=True, exist_ok=True)
    why = contracts.supported(rec, layouts)
    if why:
        raise Unsupported('signature: ' + why)
    key = key or rec['key']
    sym = 'kc_' + ENTRY + rec['name']
    wide = contracts.candidates(rec, layouts)
    return _vote(wide + contracts.narrowed(wide) + contracts.longer(wide), None, None, rec, units, work, fn_text, key, sym)


def _vote(cands, closure, live, rec, units, work, fn_text, key, sym, given=None):
    """Run the C under each contract; the one under which it runs cleanly on the most inputs wins."""
    best = None
    for c in cands:
        if c['variant'].endswith(('+small', '+long')) and best is not None and best['share'] >= VALID_SHARE:
            break      # the whole range works well enough: never test less than that
        drv = work / f"drv_{c['variant']}.c"
        drv.write_text(generate(c, sym))
        if closure is None:
            closure = Closure(units, rec, work)
            live = closure.resolve(drv)
        ok, undef, err = link(units, closure.objects('plain'), [*linkflags(c), drv, work / 'shim.c'], work / 'drv_c', work, 'plain')
        if not ok:
            raise Transient('driver does not link: ' + err[-300:])
        ok, undef, err = link(units, closure.objects('san'), ['-DSAN', *linkflags(c), drv, work / 'shim.c'], work / 'drv_san', work, 'san')
        if not ok:
            raise Unsupported('sanitized build does not link: ' + (', '.join(undef[:3]) or _first_error(err)))
        if given:
            tune, held = given
        elif c['variant'].endswith('+known'):
            from . import smatch
            tune, held = smatch.only(c, fn_text, key + ':' + c['variant'], share=1.0)      # nothing generated ran here: every input takes the values
        else:
            tune, held = vectors.make(c, fn_text, key + ':' + c['variant'])      # hints of Smatch add inputs in the checker (check.known), not here
        # A quick look before the full run: a function that mostly hangs, traps or faults under this contract is not worth minutes.
        probe = work / 'probe.bin'
        look = tune[::max(1, len(tune) // 48)][:48]      # from the whole range: the first ones are all tiny or all extreme
        probe.write_bytes(vectors.pack(look))
        first = run_driver(work / 'drv_san', probe, work / 'probe.out', len(look), timeout=25, env=SAN_ENV)
        few = c.get('real') or c.get('solved')      # inputs that were found, not generated: a handful that run is what there is
        if sum(l.startswith('!') and l != '!bug' for l in first) > 0.6 * len(first) and not few:
            seen = collections.Counter('the C does not return in time' if l.startswith('!sig 14') else 'the sanitized C stops (' + l.split(' calls=')[0][:60] + ')' for l in first if l.startswith('!') and l != '!bug')
            cand = dict(contract=c, share=0.0, valid=0, res=None, struck=[(k + ', in a first look at ' + str(len(first)) + ' inputs', n) for k, n in seen.most_common(3)])
            best = best or cand
            continue
        res, hung = {}, {}
        for label, vs in (('tune', tune), ('held', held)):
            if label == 'held' and sum(e != '~' for e in res['tune'][1]) < VALID_SHARE * len(tune) and not few:
                res['held'] = ([], [])      # this contract cannot win: do not spend the time
                continue
            vec = work / f'{label}.bin'
            vec.write_bytes(vectors.pack(vs))
            plain = run_driver(work / 'drv_c', vec, work / f'{label}.c.out', len(vs))
            san = run_driver(work / 'drv_san', vec, work / f'{label}.san.out', len(vs), env=SAN_ENV)
            res[label] = (vs, expected(plain, san))
            if label == 'tune':
                why = struck(plain, san)
            hung[label] = {i for i, (a, b) in enumerate(zip(plain, san)) if '!sig 14' in (a, b)}
        valid = sum(e != '~' for e in res['tune'][1])
        share = valid / max(1, len(res['tune'][1]))
        if c.get('world') and any(hung.values()):      # no candidate has to wait out these again
            res = {k: tuple([x for i, x in enumerate(xs) if i not in hung[k]] for xs in pair) for k, pair in res.items()}
        cand = dict(contract=c, share=share, valid=valid, res=res, struck=why)
        if best is None or share > best['share'] + 0.05:
            best = cand
        if share >= 0.9:
            break
    # A small input space (no arguments, flags, one byte) is tested completely; the usual minimum does not apply.
    small = best is not None and best['res'] is not None and len(best['res']['tune'][0]) < 1500 and not (rec['asm'] and not rec.get('trap_only'))
    enough = best is not None and best['res'] is not None and best['share'] >= VALID_SHARE and (best['valid'] >= VALID_MIN or (small and best['valid'] >= 1))
    if not enough and best is not None and best['res'] is not None and best['contract'].get('solved') and best['valid'] >= SOLVED_MIN:
        enough = True      # the solver's inputs and their neighbours: the ones the C accepts are the test (solve.py)
    if not enough and best is not None and best['res'] is not None and best['contract'].get('real') and best['valid'] >= REAL_MIN:
        # A recording on which the C stops here is a state of the kernel the test could not rebuild (a pointer the contract
        # does not name), not an input the function refuses: the recordings that do run are its inputs.
        enough = True
    if not enough:
        e = Unsupported(NO_INPUTS + (f" (best {best['share']:.0%} of inputs valid)" if best else ''))
        e.struck = (best or {}).get('struck') or []
        raise e
    held_valid = sum(e != '~' for e in best['res']['held'][1])
    distinct = len(set(e for e in best['res']['tune'][1] if e != '~'))
    return dict(**({'expose': closure.expose} if closure.expose else {}), san=SAN, contract=best['contract'], units=closure.names, shims=closure.shims, traps=closure.traps, live=live,
                tune=[v.hex() for v in best['res']['tune'][0]], tune_expected=best['res']['tune'][1],
                held=[v.hex() for v in best['res']['held'][0]], held_expected=best['res']['held'][1],
                stats=dict(tune=len(best['res']['tune'][0]), tune_valid=best['valid'], held=len(best['res']['held'][0]), held_valid=held_valid,
                           distinct_outputs=distinct, traps=sum(e == '!trap' for e in best['res']['tune'][1]), **_inputs_from(best['contract'])))


def _inputs_from(c):
    """For the reports: where the inputs came from, when it is not the generators alone (0.6.6)."""
    v = c.get('variant', '')
    if c.get('real'):
        return dict(inputs_from=f"recorded in a booted kernel ({c['real']} calls)")
    if v.endswith('+known'):
        return dict(inputs_from='generated with the values a checker (Smatch) saw callers pass in ' + str(len(c.get('known', []))) + ' named integers and fields; unproven hints, the rest generated' + (', spare bytes around objects' if '+room' in v else ''))
    if v.endswith('+walked'):
        w = c.get('walked') or {}
        more = [t for t, k in (('CPU registers set before the call', 'regs'), ('user memory that can fault', 'user'), ('kernel variables at one address in every build', 'placed')) if w.get(k)]
        return dict(inputs_from=f"made from a walk of the C line by line ({w.get('reached', '?')} of {w.get('places', '?')} places ran)" + ''.join('; ' + t for t in more))
    if c.get('solved'):
        return dict(inputs_from=f"found by a solver (KLEE: {c['solved']} paths on which the C returns), then varied" + (', spare bytes around objects' if '+room' in v else ''))
    if c.get('facts'):
        return dict(inputs_from=f"generated; {c['facts']} called function(s) answer only what their own code can return" + (', spare bytes around objects' if '+room' in v else ''))
    return dict(inputs_from='generated, spare bytes around objects') if '+room' in v else {}
