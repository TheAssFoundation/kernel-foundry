# SPDX-License-Identifier: GPL-2.0-only
"""The oracle is the original C, compiled from the exact preprocessed unit the
kernel build used, isolated so that one function can run in an ordinary
process.

Isolation is discovered, not assumed: the unit is compiled with every function
in its own section, linked with garbage collection, and whatever the linker
still asks for is fetched from the unit that defines it. A function whose
closure needs hardware, writable kernel state or anything else that cannot be
honest in user space is reported as such and set aside."""
import hashlib, json, os, re, threading
from pathlib import Path
from . import census, contract as contracts, driver, vectors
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
    'san': ['-O1', '-fno-omit-frame-pointer', '-fsanitize=address,bounds,shift,integer-divide-by-zero,unreachable,null,return,vla-bound,bool',
            '-fno-sanitize-recover=all'],
    'fuzz': ['-O1', '-fsanitize=fuzzer-no-link'],
    'cov': ['-O1', '-fprofile-instr-generate', '-fcoverage-mapping'],
}
RUNTIME = re.compile(r'^kc_(__asan|___asan|__ubsan|__sanitizer|__llvm_prof|__llvm_cov|__sancov|__start_|__stop_|__lsan|__msan)')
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
VALID_SHARE, VALID_MIN = 0.5, 150


def flags(row):
    return [f for f in row['flags'] if KEEP.match(f)]


class Units:
    """Compiled user-space objects of corpus units, cached on disk by content."""

    def __init__(self, corpus, cache):
        self.corpus, self.cache = Path(corpus).resolve(), Path(cache).resolve()
        self.cache.mkdir(parents=True, exist_ok=True)
        self.rows = {r['obj']: r for r in map(json.loads, (self.corpus / 'tu.jsonl').read_text().splitlines())}
        self.symbols = census.load_symbols(corpus)

    def obj(self, name, variant, entries=(), work=None):
        """Object for unit `name`. `entries` are functions that must be callable from outside."""
        row = self.rows[name]
        tail = ''.join(f'\n__typeof__({e}) *const {ENTRY}{e} __attribute__((used)) = {e};' for e in entries)
        ident = hashlib.sha256(json.dumps([row['i'], variant, flags(row), tail, 4 if variant == 'san' else 3]).encode()).hexdigest()[:32]
        out = self.cache / f'{ident}.o'
        if out.exists():
            return out
        work = Path(work or os.environ.get('ANVIL_SCRATCH') or '/tmp')
        src = work / f'{ident}.i'
        text = census.load_i(self.corpus, row['i'])
        if variant == 'san':
            text = HOOK.sub(HOOK_BODY, text)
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
            back = [l.split()[0] for l in names.out.splitlines() if l and RUNTIME.match(l.split()[0])]
            args = ['llvm-objcopy']
            for s in sorted(set(back)):
                args.append(f'--redefine-sym={s}={s[3:]}')
            for e in entries:
                args.append(f'--globalize-symbol=kc_{ENTRY}{e}')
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
    return r.ok, undef, r.err


class Closure:
    """The set of units and shims one function needs to run alone."""

    def __init__(self, units, rec, work):
        self.units, self.rec, self.work = units, rec, Path(work)
        self.names = [rec['tu']]
        self.shims, self.traps = [], []

    def objects(self, variant):
        entry = [self.rec['name']]
        return [self.units.obj(n, variant, entries=entry if n == self.rec['tu'] else (), work=self.work) for n in self.names]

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
            grew = False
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
                    if owners[0] in self.names:
                        raise Unsupported('needs ' + n + ', which its unit does not emit')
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
            elif sec.startswith(('.data.', '.bss.')) and not sec.startswith(('.data.rel.ro', '.data..ro_after_init')):
                state.append(sec.split('.', 2)[2])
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


def run_driver(exe, vec, out, n, timeout=None, env=None):
    r = run([exe, vec, out], timeout=timeout or 60, env=env)
    lines = read_lines(out)
    if r.timed_out or len(lines) != n:
        # A wedged driver is the candidate's doing; pad so the caller sees which vectors never answered.
        lines = (lines + ['!lost'] * n)[:n]
    return lines


SAN_ENV = dict(os.environ, ASAN_OPTIONS='abort_on_error=1:detect_leaks=0:allocator_may_return_null=1:handle_segv=0:handle_abort=0:symbolize=0:print_summary=0',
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


def build(rec, units, work, fn_text, key=None, layouts=None):
    """Build and validate the oracle for one function. Returns a dict that fully describes how to check a candidate."""
    work = Path(work); work.mkdir(parents=True, exist_ok=True)
    why = contracts.supported(rec, layouts)
    if why:
        raise Unsupported('signature: ' + why)
    key = key or rec['key']
    sym = 'kc_' + ENTRY + rec['name']
    best = None
    closure, live = None, None
    wide = contracts.candidates(rec, layouts)
    for c in wide + contracts.narrowed(wide):
        if c['variant'].endswith('+small') and best is not None and best['share'] >= VALID_SHARE:
            break      # the whole range works well enough: never test less than that
        drv = work / f"drv_{c['variant']}.c"
        drv.write_text(driver.generate(c, sym))
        if closure is None:
            closure = Closure(units, rec, work)
            live = closure.resolve(drv)
        ok, undef, err = link(units, closure.objects('plain'), [drv, work / 'shim.c'], work / 'drv_c', work, 'plain')
        if not ok:
            raise Transient('driver does not link: ' + err[-300:])
        ok, undef, err = link(units, closure.objects('san'), ['-DSAN', drv, work / 'shim.c'], work / 'drv_san', work, 'san')
        if not ok:
            raise Unsupported('sanitized build does not link: ' + (', '.join(undef[:3]) or _first_error(err)))
        tune, held = vectors.make(c, fn_text, key + ':' + c['variant'])
        # A quick look before the full run: a function that mostly hangs, traps or faults under this contract is not worth minutes.
        probe = work / 'probe.bin'
        look = tune[::max(1, len(tune) // 48)][:48]      # from the whole range: the first ones are all tiny or all extreme
        probe.write_bytes(vectors.pack(look))
        first = run_driver(work / 'drv_san', probe, work / 'probe.out', len(look), timeout=25, env=SAN_ENV)
        if sum(l.startswith('!') and l != '!bug' for l in first) > 0.6 * len(first):
            cand = dict(contract=c, share=0.0, valid=0, res=None)
            best = best or cand
            continue
        res = {}
        for label, vs in (('tune', tune), ('held', held)):
            vec = work / f'{label}.bin'
            vec.write_bytes(vectors.pack(vs))
            plain = run_driver(work / 'drv_c', vec, work / f'{label}.c.out', len(vs))
            san = run_driver(work / 'drv_san', vec, work / f'{label}.san.out', len(vs), env=SAN_ENV)
            res[label] = (vs, expected(plain, san))
        valid = sum(e != '~' for e in res['tune'][1])
        share = valid / max(1, len(res['tune'][1]))
        cand = dict(contract=c, share=share, valid=valid, res=res)
        if best is None or share > best['share'] + 0.05:
            best = cand
        if share >= 0.9:
            break
    # A small input space (no arguments, flags, one byte) is tested completely; the usual minimum does not apply.
    small = best is not None and best['res'] is not None and len(best['res']['tune'][0]) < 1500 and not (rec['asm'] and not rec.get('trap_only'))
    enough = best is not None and best['res'] is not None and best['share'] >= VALID_SHARE and (best['valid'] >= VALID_MIN or (small and best['valid'] >= 1))
    if not enough:
        raise Unsupported('no input contract under which the C runs cleanly' + (f" (best {best['share']:.0%} of inputs valid)" if best else ''))
    held_valid = sum(e != '~' for e in best['res']['held'][1])
    distinct = len(set(e for e in best['res']['tune'][1] if e != '~'))
    return dict(contract=best['contract'], units=closure.names, shims=closure.shims, traps=closure.traps, live=live,
                tune=[v.hex() for v in best['res']['tune'][0]], tune_expected=best['res']['tune'][1],
                held=[v.hex() for v in best['res']['held'][0]], held_expected=best['res']['held'][1],
                stats=dict(tune=len(best['res']['tune'][0]), tune_valid=best['valid'], held=len(best['res']['held'][0]), held_valid=held_valid,
                           distinct_outputs=distinct, traps=sum(e == '!trap' for e in best['res']['tune'][1])))
