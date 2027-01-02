# SPDX-License-Identifier: GPL-2.0-only
"""Judge one Rust candidate against its oracle.

A candidate passes only if it compiles without std, exports the exact ABI,
reproduces every in-contract output on the visible inputs and on the held-out
inputs it could never have been repaired against, and if the same test set
demonstrably rejects damaged copies of it (a check that cannot fail proves
nothing). Every failure comes back as text a translator can act on."""
import hashlib, json, os, random, re, time
from pathlib import Path
from . import patience
from . import contract as contracts, vectors
from .oracle import ENTRY, link, linkflags, run_driver, read_lines, LIBC
from .engine import Transient
from .proc import run

PRELUDE = '''#![no_std]
#![allow(unused, non_snake_case, non_camel_case_types, non_upper_case_globals, unused_unsafe, unsafe_op_in_unsafe_fn)]
extern "C" { fn abort() -> !; }
#[panic_handler]
fn __anvil_panic(_: &core::panic::PanicInfo) -> ! { unsafe { abort() } }
// ---- candidate ----
'''
RUSTC = ['rustc', '--edition', '2021', '--crate-type', 'staticlib', '--crate-name', 'cand', '-C', 'panic=abort', '-C', 'opt-level=2',
         '-C', 'overflow-checks=on', '-C', 'debug-assertions=off', '-C', 'codegen-units=1', '--cap-lints', 'allow']
HOST_OK = {'abort', 'memcpy', 'memmove', 'memset', 'memcmp', 'bcmp', 'strlen', '_Unwind_Resume', 'rust_eh_personality'}


class Verdict(dict):
    @property
    def passed(self):
        return self['verdict'] == 'pass'


def fail(stage, feedback, **extra):
    return Verdict(verdict='fail', stage=stage, feedback=feedback[:6000], **extra)


def clean(src):
    """Remove what belongs to the harness, not to the function: crate attributes and a panic handler."""
    src = re.sub(r'^\s*#!\[[^\]]*\]\s*$', '', src, flags=re.M)
    src = re.sub(r'#\[panic_handler\]\s*(?:pub\s+)?fn\s+\w+\s*\([^)]*\)\s*->\s*!\s*\{(?:[^{}]|\{[^{}]*\})*\}', '', src)
    return src.strip() + '\n'


def compile_rust(src, work, name='cand', timeout=180, flags=()):
    work = Path(work)
    rs = work / f'{name}.rs'
    rs.write_text(PRELUDE + clean(src))
    lib = work / f'lib{name}.a'
    # Panic messages name the source file. Give every compilation the same name, so that the same text always becomes
    # the same object code wherever it lies (object_id compares byte for byte).
    r = run([*RUSTC, *flags, f'--remap-path-prefix={rs}=candidate.rs', '-o', lib, rs], timeout=timeout, cwd=work)
    if r.timed_out:
        raise Transient('rustc timed out')
    if not r.ok:
        err = re.sub(r'\n\s*= note: .*', '', r.err)
        err = err.replace(str(rs), 'candidate.rs')
        # line numbers must refer to what the translator wrote
        shift = PRELUDE.count('\n')
        err = re.sub(r'candidate\.rs:(\d+):', lambda m: f'candidate.rs:{max(1, int(m.group(1)) - shift)}:', err)
        err = re.sub(r'^(\s*)(\d+)(\s*\|)', lambda m: f'{m.group(1)}{max(1, int(m.group(2)) - shift)}{m.group(3)}', err, flags=re.M)
        return None, err
    return lib, ''


def externals(lib):
    """(defined, undefined-outside-the-archive, can_panic) for a static library."""
    r = run(['llvm-nm', '--format=posix', lib], timeout=120)
    if not r.ok:
        raise Transient('llvm-nm: ' + r.text(200))
    defined, own_undefined, panics = set(), set(), False
    member, first = '', None
    for line in r.out.splitlines():
        if line.endswith(':') and len(line.split()) == 1:
            member = line; first = first or member
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        if parts[1] in 'Uw':
            # only what the candidate's own object asks for; the Rust runtime members bring their own baggage
            if member == first:
                own_undefined.add(parts[0])
                if 'panicking' in parts[0] or 'panic' in parts[0]:
                    panics = True
        else:
            defined.add(parts[0])
    return defined, own_undefined - defined, panics


OWN_OBJECT = re.compile(r'\.cand\.[0-9a-z]+-cgu\.\d+\.rcgu\.o$')     # RUSTC names the crate `cand`


def object_id(lib):
    """Fingerprint of the object code rustc produced for the candidate itself (the rest of the library is `core`, the same
    for everyone). Two candidates with the same fingerprint hand the linker identical input: they are one program.
    None if the candidate's object cannot be singled out; then nothing is concluded."""
    r = run(['llvm-ar', 't', lib], timeout=60)
    own = [m for m in r.out.split('\n') if OWN_OBJECT.search(m)] if r.ok else []
    if not own:
        return None
    h = hashlib.sha256()
    for m in own:
        o = run(['llvm-ar', 'p', lib, m], timeout=60, binary=True)
        if not o.ok or not o.out:
            return None
        h.update(len(o.out).to_bytes(8, 'little')); h.update(o.out)
    return h.hexdigest()


def compare(expected, got):
    bad = []
    counted = 0
    for i, (e, g) in enumerate(zip(expected, got)):
        if e == '~':
            continue
        counted += 1
        if e == '!trap':
            if not g.startswith(('!sig 6', '!bug', '!sig 4')):    # a Rust panic aborts; an explicit trap is also a stop
                bad.append(i)
        elif e != g:
            bad.append(i)
    return counted, bad


def explain(oracle, work, indices, got):
    """Human-readable account of a few failing inputs, from verbose runs of both sides."""
    out = []
    for i in indices[:3]:
        c = run([work / 'drv_c', work / 'tune.bin', work / 'x', str(i)], timeout=20)
        r = run([work / 'drv_rs', work / 'tune.bin', work / 'x', str(i)], timeout=20)
        want = c.out.strip() if c.ok else 'the C function stops the kernel here (BUG); the Rust must panic'
        if oracle['tune_expected'][i] == '!trap':
            want = (c.out.strip().split('\n')[0] + '\nthe C function stops the kernel here (BUG); the Rust must panic!()').strip()
        have = r.out.strip() if r.ok else (r.out.strip() + f"\n{_how(got[i])}").strip()
        out.append(f'input {len(out) + 1}:\n' + account(want, have))
    return '\n'.join(out)


ACCOUNT = 1700      # characters of one input's account: three of them and the first line fit into what `fail` keeps


def account(want, have, room=ACCOUNT):
    """What the C and the Rust did on one input, for the translator. Both whole when they are short. When they are long
    (0.6.9: `filename_create` makes 13 calls before the two part, the C's account alone filled the 6,000 characters a
    refusal keeps, and the translator was never shown its own side): the start they share, cut in the middle, then each
    side from the first line that differs."""
    ind = lambda t: t.replace('\n', '\n    ')
    if len(want) + len(have) <= room:
        return '  C original:\n    ' + ind(want) + '\n  your Rust:\n    ' + ind(have)
    w, h = want.split('\n'), have.split('\n')
    k = next((i for i, (a, b) in enumerate(zip(w, h)) if a != b), min(len(w), len(h)))
    def some(lines, n):
        t = '\n'.join(lines)
        return t if len(t) <= n else t[:n].rsplit('\n', 1)[0] + '\n(cut off here)'
    same = w[:k]
    head = '\n'.join(same)
    if len(head) > room // 2:
        first = some(same, room // 3).split('\n')
        last = same[-4:]
        head = '\n'.join(first[:-1] if first[-1] == '(cut off here)' else first) + f'\n(... {max(0, len(same) - len(first) - len(last) + 1)} more lines that are the same on both sides ...)\n' + '\n'.join(l[:200] for l in last)
    side = max(200, (room - min(len(head), room // 2 + 900)) // 2)
    return ((f'  the same in the C original and in your Rust (lines 1 to {k}):\n    ' + ind(head) + '\n') if same else '') + \
        '  C original, from the first line that differs:\n    ' + ind(some(w[k:], side) or '(nothing more)') + \
        '\n  your Rust, from the first line that differs:\n    ' + ind(some(h[k:], side) or '(nothing more)')


def _how(line):
    return {'!sig 6': 'panicked (overflow check, bounds check, unwrap or explicit panic)', '!sig 11': 'crashed with a segmentation fault',
            '!sig 14': 'did not return within 1 second', '!sig 4': 'executed an illegal instruction / unreachable', '!lost': 'never returned'}.get(line, 'ended with ' + line)


def build_candidate(oracle, units, rec, src, work, name='cand', seen=None, role='copy', flags=(), fuzzer=None, variant='plain', swap=None, more=()):
    """Compile and link the candidate's driver. Returns (exe, Verdict-or-None, facts).

    `seen` maps object fingerprints to the role of the candidate that had them ('translation' or 'copy'). A candidate
    whose object code is already in it is that same program again: it is not linked and the verdict's stage is
    'same-code', with the earlier role as feedback. A new fingerprint is recorded under `role`.

    `fuzzer`: the driver compiled for libFuzzer (fuzz.driver); the program is then a fuzzer over the candidate, and `flags`
    are the rustc flags that let it see the candidate's branches."""
    work = Path(work)
    c = oracle['contract']
    try:
        lib, err = compile_rust(src, work, name, flags=flags, **({} if role == 'translation' else dict(timeout=45)))
    except Transient:
        if role == 'translation':
            raise
        # The damage hit something evaluated at compile time (a table built by a loop that now never ends).
        return None, fail('compile', 'the copy does not finish compiling'), {}
    if lib is None:
        return None, fail('compile', 'rustc rejected the translation:\n' + err[-3500:]), {}
    if seen is not None:
        oid = object_id(lib)
        if oid in seen:
            return None, fail('same-code', seen[oid]), {}
        if oid is not None:
            seen[oid] = role
    defined, undefined, panics = externals(lib)
    if c['name'] not in defined:
        return None, fail('abi', f"the compiled output does not export `{c['name']}`. Declare it exactly as:\n{contracts.rust_signature(c)}"), {}
    redef = [f"--redefine-sym={c['name']}=kr_{c['name']}"]
    w = c.get('world')
    world = {x['sym'] for x in (*w['globals'], *w['consts'])} | {s['name'] for s in w['stubs']} | set(w['asm']) if w else set()
    for u in sorted(undefined):
        if swap and u in swap:      # this C function is reached through something else (junk_problem)
            redef.append(f'--redefine-sym={u}={swap[u]}')
            continue
        if u in world:
            redef.append(f'--redefine-sym={u}=kc_{u}')
            continue
        if u in HOST_OK:
            continue
        owners = units.symbols.get(u, [])
        # Kernel functions first: many of them start with `__` too (__lookup_mnt, __dma_sync_sg_for_cpu).
        if any(o in oracle['units'] for o in owners) or u in LIBC:
            redef.append(f'--redefine-sym={u}=kc_{u}')
        elif u.startswith(('_ZN', '_RN', '__')):     # Rust's own and the compiler's runtime
            continue
        else:
            return None, fail('link', f'the translation calls `{u}`, which is not available. Use only `core` and the kernel functions listed in the task; '
                              'write everything else inline.'), {}
    lib2 = work / f'lib{name}2.a'
    r = run(['llvm-objcopy', *redef, lib, lib2], timeout=120)
    if not r.ok:
        raise Transient('llvm-objcopy: ' + r.text(200))
    entry = work / f'{name}_entry.c'
    entry.write_text(f"extern void kr_{c['name']}(void);\nvoid *const kc_{ENTRY}{c['name']} = (void*)kr_{c['name']};\n"
                     "void rust_eh_personality(void) {}\n")
    # `variant` 'san': the C around the candidate is the sanitized build, whose driver puts every object between guard
    # zones (with rustc's own AddressSanitizer in `flags` the candidate's reads and writes are then watched too).
    if oracle.get('expose'):
        objs = _closure(oracle, units, rec, work).objects(variant)
    else:
        objs = [units.obj(n, variant, work=work) for n in oracle['units']]
    exe = work / f'drv_{name}'
    ok, undef, lerr = link(units, [lib2, *objs], [*(['-DSAN'] if variant == 'san' else []), *linkflags(c), fuzzer or work / 'drv.c', entry, work / 'shim.c', *more], exe, work, 'fuzz' if fuzzer else variant)
    if not ok:
        if undef:
            # Most often the translation itself never named these: it called a kernel function that the compiler folded
            # into the original, and the linker then wanted what that function's separate copy needs. Name the call.
            from .translate import folded, callable_now
            gone = folded(oracle, undefined, units.symbols)
            if gone:
                may = callable_now(oracle)
                return None, fail('link', 'the translation calls ' + ', '.join(f'`{g}`' for g in gone[:6]) + '. In this build the compiler folded '
                                  + ('that function' if len(gone) == 1 else 'those functions') + ' into the original, so there is nothing to call: '
                                  'write what it does inline, from the preprocessed source. '
                                  + ('Kernel functions you may call: ' + ', '.join(f'`{m}`' for m in may) + '.' if may and not c.get('world')
                                     else 'Call only what the task lists.')), {}
            return None, fail('link', 'the translation refers to undefined symbols: ' + ', '.join(u.removeprefix('kc_') for u in undef[:6])), {}
        raise Transient('candidate link failed: ' + lerr[-300:])
    return exe, None, dict(can_panic=panics)


def prepare(oracle, units, rec, work):
    """Recreate the oracle's files in a scratch folder (driver source, shims, vectors, C driver for explanations)."""
    from .oracle import generate
    work = Path(work); work.mkdir(parents=True, exist_ok=True)
    (work / 'drv.c').write_text(generate(oracle['contract'], 'kc_' + ENTRY + rec['name']))
    cl = _closure(oracle, units, rec, work)
    (work / 'shim.c').write_text(cl.shim_source())
    (work / 'tune.bin').write_bytes(vectors.pack([bytes.fromhex(v) for v in oracle['tune']]))
    (work / 'held.bin').write_bytes(vectors.pack([bytes.fromhex(v) for v in oracle['held']]))
    ok, undef, err = link(units, cl.objects('plain'), [*linkflags(oracle['contract']), work / 'drv.c', work / 'shim.c'], work / 'drv_c', work, 'plain')
    if not ok:
        raise Transient('oracle driver no longer links: ' + err[-300:])


def brief(oracle, units, rec, work, n=14, most=2200):
    """Exact facts about the C original for the translator, from this build and nothing else (0.6.0):

      examples  what the compiled C answers to `n` of the visible test inputs, in the words the checker uses when it
                refuses (arguments, result, memory afterwards, calls made). Inputs with different answers come first.
                The hidden inputs are never shown.
      asm       the function as the compiler made it for these tests.

    Returns dict(examples=[text, ...], total=number of visible inputs, asm=text)."""
    work = Path(work)
    prepare(oracle, units, rec, work)
    exp = oracle['tune_expected']
    order, kinds = [], {}
    for i, e in enumerate(exp):
        kinds.setdefault(str(e).split(' ')[0], []).append(i)
    lists = list(kinds.values())
    while lists and len(order) < n:          # one of each kind of answer, then a second of each, ...
        for l in lists:
            if l and len(order) < n:
                order.append(l.pop(0))
        lists = [l for l in lists if l]
    examples = []
    for i in order:
        c = run([work / 'drv_c', work / 'tune.bin', work / 'x', str(i)], timeout=20)
        text = c.out.strip()
        if exp[i] == '!trap' or not c.ok:
            text = (text.split('\n')[0] + '\nthe C function stops the kernel here (BUG); the Rust must panic!()').strip()
        if text:
            examples.append(text if len(text) <= most else text[:most] + ' ...')
    asm = ''
    try:
        cl = _closure(oracle, units, rec, work)
        obj = cl.objects('plain')[cl.names.index(rec['tu'])]
        r = run(['llvm-objdump', '-d', '-r', '--no-show-raw-insn', '--no-leading-addr', '--x86-asm-syntax=intel',
                 f"--disassemble-symbols=kc_{rec['name']}", obj], timeout=60)
        if r.ok and f"<kc_{rec['name']}>:" in r.out:
            asm = re.sub(r'\bkc_(?!' + re.escape(ENTRY) + ')', '', r.out[r.out.index(f"<kc_{rec['name']}>:") - 1:]).strip()
    except Exception:       # a convenience for the reader: never a reason to lose the request
        asm = ''
    return dict(examples=examples, total=len(exp), asm=asm)


# How often the C is asked again (0.6.2; once until then). An answer that changes from run to run with even odds slipped
# through one repeat half of the time, and the verdict went with the luck of that run (`try_to_grab_pending` prints the
# processor's flags: accepted, weak, weak, refused in four runs).
ASK_AGAIN = 3
EXTRA = 4000         # inputs asked for around the translation's own constants (a function with a world makes fewer)
# The share of its answers the C may take back and still be the judge. Above it the same translation was accepted in one run and
# refused in the next (`do_user_addr_fault` 15 %, `try_to_grab_pending` every answer); such a result is weak, with that reason.
UNSTEADY = 0.10


LOST_MAX = 40      # more inputs than this lose their answer: the rest is not asked one timeout at a time


def answers(exe, vecs, work, tag, timeout, env=None, file=None):
    """What the test program says to every input, also after one on which it stops answering (0.7.6, owner's handoff of
    2 January 2027, A3). Until then one input without an answer (the program timed out, or printed fewer answers than
    inputs) threw the whole function out as a passing fault, every time the same way: `ntp_drain_time_offset` went round
    for days. Now that input is '!lost', an answer the C took back like any other, and the rest is asked from the next
    input on. After LOST_MAX such inputs the remaining ones are '!lost' too. Returns (answers, how many were lost)."""
    work = Path(work); n = len(vecs)
    out = run_driver(exe, file or _packed(vecs, work / f'{tag}.bin'), work / f'{tag}.out', n, timeout=timeout, env=env)
    lost = at = 0
    while '!lost' in out[at:]:
        i = out.index('!lost', at); lost += 1      # run_driver pads from the first input without an answer on
        if i + 1 >= n:
            break
        if lost >= LOST_MAX:
            lost += n - i - 1      # the padding stays: not asked one timeout at a time
            break
        rest = vecs[i + 1:]; at = i + 1
        out = out[:at] + run_driver(exe, _packed(rest, work / f'{tag}.rest.bin'), work / f'{tag}.rest.out', len(rest), timeout=timeout, env=env)
    return out, lost


def _packed(vecs, path):
    path.write_bytes(vectors.pack(vecs)); return path


def settle(oracle, work):
    """Ask the C again. An input on which it no longer gives its stored answer (it read memory that is not its own, which
    the sanitizer cannot see in inline assembly) says nothing about a translation and does not count."""
    out, unstable = dict(oracle), 0
    for label in ('tune', 'held'):
        exp = list(oracle[label + '_expected'])
        for again in range(ASK_AGAIN):
            # an input that loses its answer is struck like any other answer the C takes back; too many, and the share
            # UNSTEADY (check) says "no steady judge" as for every function the C wavers on
            now, _ = answers(work / 'drv_c', [bytes.fromhex(v) for v in oracle[label]], work, f'{label}.c', 180, file=work / f'{label}.bin')
            for i, (e, g) in enumerate(zip(exp, now)):
                if e != '~' and (g != '!bug' if e == '!trap' else g != e):
                    exp[i] = '~'; unstable += 1
        out[label + '_expected'] = exp
    return out, unstable


# Filler for the second program of the C (elsewhere): patterned bytes in every kind of section, before and after the driver.
FILLER = '''#define KEEP(s) __attribute__((used, retain, section(s), aligned(64)))
KEEP(".rodata.anvil_%(n)s") static const unsigned char r_%(n)s[%(size)d] = {[0 ... %(size)d - 1] = 0x%(byte)x};
KEEP(".data.anvil_%(n)s") static unsigned char d_%(n)s[%(size)d] = {[0 ... %(size)d - 1] = 0x%(byte)x};
KEEP(".bss.anvil_%(n)s") static unsigned char b_%(n)s[%(size)d];
__attribute__((used, retain)) static void t_%(n)s(void) { __asm__(".fill %(size)d, 1, 0x%(byte)x"); }
'''


def elsewhere(oracle, units, rec, work):
    """The C original once more, the same code and the same driver, linked at another address with filler around it (0.6.4).
    None if it does not link.

    An input can hold a number that happens to be an address inside the test program (a fuzzer finds such numbers: bytes of
    a union nobody told it is a pointer), or lead the C past the end of its object. The C then reads the program itself, its
    answer depends on what the linker put there, and the program with the Rust in it is another program: the same
    translation "differs" and nothing it could say would match. Found 30 December 2026: `bio_iov_vecs_to_alloc` and
    `iov_iter_npages_cap` were refused 16 times each, by every model, over the pointer 0x2023d4."""
    work, exe = Path(work), Path(work) / 'drv_c_elsewhere'
    if exe.exists():
        return exe
    for n, size, byte in (('before', 4672, 0xA7), ('after', 9024, 0xC3)):
        (work / f'filler_{n}.c').write_text(FILLER % dict(n=n, size=size, byte=byte))
    world = oracle['contract'].get('world')
    ok, _, _ = link(units, _closure(oracle, units, rec, work).objects('plain'),
                    [f"-Wl,--image-base={'0x6b6b0000' if world else '0x3a7b0000'}", work / 'filler_before.c', work / 'drv.c', work / 'filler_after.c', work / 'shim.c'],
                    exe, work, 'plain')
    return exe if ok else None


ALONE = 600      # seconds for asking late inputs one by one, all together


def confirm(exe, vectors_file, exp, got, bad, work, timeout=120, moved=None):
    """Before an input counts against a translation, both sides are asked again (0.6.2). Returns (exp, bad, how many
    inputs the C took back).

    Found by `anvil controls` on 29 December 2026: the same translation was refused in one run and accepted in the
    next. The C answered an input differently from run to run (it prints a value it never set, such as the processor's
    flags), or one side hit the one-second limit once while eight checks ran side by side. Neither says anything about
    the translation. An input the C answers differently in any of two more runs is taken out; an input on which the
    translation only ran out of time is asked twice more and forgiven if it then gives the C's answer.

    `moved()` gives the same C at another address (elsewhere): an input on which that one answers differently is judged by
    where the linker put things, not by the function, and is taken out as well."""
    exp, n, took_back = list(exp), len(exp), 0
    for again in range(2):
        now = run_driver(work / 'drv_c', vectors_file, work / f'again.c{again}.out', n, timeout=timeout)
        for i in bad:
            if exp[i] != '~' and (now[i] != '!bug' if exp[i] == '!trap' else now[i] != exp[i]):
                exp[i] = '~'; took_back += 1
    bad = [i for i in bad if exp[i] != '~']
    # Many inputs without an answer: the row was cut off (a busy machine), or many inputs loop for long. The whole row is asked
    # again, up to twice, and only a missing answer is replaced by what comes now; a different answer stays a difference.
    # Until 0.6.4 forty of them were asked alone and the rest counted against the translation (`string_escape_mem`: 331 of 599
    # "differ", with the same words on both sides; `get_nth_bh`, a loop of up to four billion rounds: 173 of 1,709).
    late = lambda: [i for i in bad if got[i].startswith(('!sig 14', '!lost'))]
    for again in range(2):
        if len(late()) <= 40:
            break
        now, got = run_driver(exe, vectors_file, work / 'again.rs.out', n, timeout=2 * timeout), list(got)
        for i in late():
            got[i] = now[i]
        still = set(compare(exp, got)[1])
        bad = [i for i in bad if i in still]
    # Out of time in the row of all inputs (60 ms of processor time each with a world, a second without): asked alone, with
    # two seconds, and compared with the C asked the same way, word for word.
    # The same for any input that differs, when they are few: the row of inputs runs in one process, and a function that reads
    # what an earlier input left behind answers by the order it was asked in (`__vma_atomic_valid_flag`: its one differing
    # input matched as soon as it was asked first). One call on the given state is the contract, so asked alone decides.
    # Every late input is asked, not only the first forty (0.6.4): a translation with a long loop is slower than the C by a
    # little and was refused for the forty-first (`_perf_event_enable`: 70 late, no answer that differs). One that fails alone
    # as well settles it, so a real endless loop costs two tries, not hundreds.
    only_late, began = set(late()), time.monotonic()
    ask = sorted(only_late) if len(only_late) == len(bad) else [i for i in bad if len(bad) <= 40 or i in only_late][:40]
    for i in ask:
        if time.monotonic() - began > ALONE:
            raise Transient('too many inputs run to the time limit to ask each one alone')
        for again in range(2):
            c = run([work / 'drv_c', vectors_file, work / 'x', str(i)], timeout=20)
            r = run([exe, vectors_file, work / 'x', str(i)], timeout=20)
            if c.ok and r.ok and c.out == r.out:
                bad = [b for b in bad if b != i]
                break
        else:
            if len(ask) > 40:
                break      # not merely late: refused, whatever the others say
    other = moved() if bad and moved else None
    if other:
        now = run_driver(other, vectors_file, work / 'again.moved.out', n, timeout=timeout)
        for i in bad:
            if now[i] != ('!bug' if exp[i] == '!trap' else exp[i]) and not now[i].startswith(('!sig 14', '!lost')):      # a clock that ran out says nothing
                exp[i] = '~'; took_back += 1
        bad = [i for i in bad if exp[i] != '~']
    return exp, bad, took_back


def _fields(src, name):
    """Names of the fields of `struct name { ... }` in Rust source, or [] (not declared, generic, a tuple struct)."""
    m = re.search(r'\bstruct\s+' + re.escape(name) + r'\s*\{', src)
    if not m:
        return []
    depth, i, body = 1, m.end(), []
    while i < len(src) and depth:
        ch = src[i]
        depth += ch in '{([<' and not (ch == '<' and src[i - 1] == '-')
        depth -= ch in '})]' or (ch == '>' and src[i - 1] not in '-=')
        if depth >= 1:
            body.append(ch if depth == 1 else ' ')
        i += 1
    body = re.sub(r'//[^\n]*', '', ''.join(body))
    return [f for f in re.findall(r'(?:^|,)\s*(?:pub(?:\s*\([^)]*\))?\s+)?([A-Za-z_]\w*)\s*:', body) if not f.startswith('_')]


def _c_offsets(p, field):
    """Byte offsets at which the C record of parameter `p` has something called `field`; empty when it cannot be said."""
    rows = [(l['path'], l['off']) for l in (*p.get('leaves', []), *p.get('ptrs', [])) if 'off' in l and l.get('path')]
    bits = {l['path'] for l in p.get('leaves', []) if l['kind'] == 'bits'}
    if field in bits or any(b.startswith((field + '.', field + '[')) for b in bits):
        return set()
    exact = {o for q, o in rows if q == field}
    if exact:
        return exact
    inside = {o for q, o in rows if q.startswith((field + '.', field + '['))}
    if inside:
        return {min(inside)}
    return {o for q, o in rows if re.sub(r'\[\d+\]$', '', q.rsplit('.', 1)[-1]) == field}


def offset_problem(c, src, work):
    """A named field of a record argument that the translation declares at another byte than the C has it.

    The Rust compiler is asked where each field lies (an array type of an impossible length makes it print the real
    one); the C side comes from the contract, which has it from clang. Random inputs find such a mistake only when the
    wrong and the right byte happen to differ in a way the function shows: `choose_sched_idle_rq` read `policy` at
    byte 680 instead of 768 and passed 3,669 inputs. Returns a message for the translator or None."""
    probes = []
    for p in c['params']:
        t = p.get('tname', '')
        if p.get('role') != 'rec' or p.get('opaque') or not re.fullmatch(r'[A-Za-z_]\w*', t):
            continue
        for f in _fields(src, t):
            # Only what the code reads or writes: a field declared for completeness and never touched changes nothing
            # (`bio_offset_from_zone_start` had `bi_end_io` 8 bytes off behind the two fields it uses, and is right).
            if not re.search(r'\.\s*' + re.escape(f) + r'\b', src):
                continue
            want = _c_offsets(p, f)
            if want:
                probes.append((t, f, want, p))
    if not probes:
        return None
    work = Path(work)
    rs = work / 'offsets.rs'
    head = PRELUDE + clean(src) + '\n'
    rs.write_text(head + ''.join(f'const _: [(); 987654321] = [(); core::mem::offset_of!({t}, {f})];\n' for t, f, _, _ in probes))
    r = run([*RUSTC[:3], '--crate-type', 'lib', '--crate-name', 'cand', '--emit', 'metadata', '--cap-lints', 'allow', '--error-format', 'short',
             '-o', work / 'offsets.rmeta', rs], timeout=60, cwd=work)
    first = head.count('\n') + 1
    bad = []
    for m in re.finditer(r'offsets\.rs:(\d+):\d+: error\[E0308\][^\n]*?987654321[^\n]*?(\d+)', r.err):
        i = int(m.group(1)) - first
        if 0 <= i < len(probes):
            t, f, want, p = probes[i]
            got = int(m.group(2))
            if got not in want:
                bad.append(f"`{t}.{f}` is at byte {got} in the Rust declaration, the C has it at byte {' or '.join(map(str, sorted(want)))} "
                           f"(`{p['cname']}`, {p['size']} bytes)")
    if not bad:
        return None
    return ('The record declarations do not match the C layout:\n  ' + '\n  '.join(bad[:12])
            + '\nDeclare every field at exactly the byte offset listed in the task (padding arrays between them), then read and write through those fields.')


def trap_problem(units, rec, src, only=None):
    """What the trap checks say to this translation, as one message for the translator, or None. Never a reason to fail the check itself."""
    try:
        from . import census, facts
        card = facts.lint_card(units.corpus, rec.get('key'))
        if card is None:
            return None
        pre = census.load_i(units.corpus, units.rows[rec['tu']]['i'])[rec['start']:rec['stop']].decode('utf8', 'replace')
        found = [f for f in facts.lint(card, src, pre) if only is None or f[0] in only]
    except Exception:
        return None
    return ('The translation breaks a rule that the tests may not show:\n- ' + '\n- '.join(m for _, m in found)) if found else None


JUNK = 0xA5C3A5C3A5C3A5C3


def junk_problem(oracle, units, rec, src, work):
    """The running test for a declaration that is wider than the C (0.7.2, A-DECL1). A C function that returns a `bool`
    sets 8 bits of the return register, an `int` 32, a `void` none; what lies above is whatever was there, and in a test
    it mostly happens to be zero. Here every such function the translation calls is reached through a few instructions
    that call it and then fill the bits the C does not set with junk. A translation that reads only what the C returns
    answers as before; one that reads more answers differently, and that is said. To be sure the detour itself changes
    nothing (a translation may store the function's address), a difference only counts when the same detour WITHOUT the
    junk gives the right answers. ANVIL_JUNK=0: off."""
    if os.environ.get('ANVIL_JUNK', '1') == '0':
        return None
    try:
        from . import facts
        rets = facts.rets(units.corpus)
    except Exception:
        return None
    if not rets:
        return None
    text = re.sub(r'//[^\n]*', '', src)
    called = {n for block in re.findall(r'extern\s+"C"\s*\{([^}]*)\}', text) for n in re.findall(r'\bfn\s+(\w+)\s*\(', block)}
    names = sorted(n for n in called if rets.get(n) is not None and rets[n] < 64 and n != oracle['contract']['name'])
    if not names:
        return None
    n = len(oracle['tune'])

    def answers(tag, junk):
        body = ['__asm__(".data\\nanvil_jk_stack: .zero 4096\\n.globl anvil_jk_sp\\nanvil_jk_sp: .quad anvil_jk_stack\\n.text\\n");']
        for f in names:
            mask = (junk & ~((1 << rets[f]) - 1)) & (2 ** 64 - 1)
            body.append(f'__asm__(".globl anvil_jk_{f}\\nanvil_jk_{f}:\\n pop %r11\\n mov anvil_jk_sp(%rip), %r10\\n mov %r11, (%r10)\\n add $8, %r10\\n mov %r10, anvil_jk_sp(%rip)\\n'
                        f' call kc_{f}\\n mov anvil_jk_sp(%rip), %r10\\n sub $8, %r10\\n mov %r10, anvil_jk_sp(%rip)\\n mov (%r10), %r10\\n movabs ${mask:#x}, %r11\\n or %r11, %rax\\n jmp *%r10\\n");')
        tramp = work / f'{tag}_tramp.c'
        tramp.write_text('\n'.join(body) + '\n')
        exe, verdict, _ = build_candidate(oracle, units, rec, src, work, tag, swap={f: f'anvil_jk_{f}' for f in names}, more=(tramp,))
        if verdict is not None:
            return None
        return run_driver(exe, work / 'tune.bin', work / f'{tag}.out', n, timeout=180)
    try:
        got = answers('jk', JUNK)
        if got is None:
            return None
        counted, bad = compare(oracle['tune_expected'], got)
        if not bad:
            return None
        plain = answers('jk0', 0)
        if plain is None or compare(oracle['tune_expected'], plain)[1]:
            return None      # the detour alone changes the answers: this test says nothing here
    except Transient:
        return None
    wide = [f for f in names if re.search(r'\bfn\s+' + re.escape(f) + r'\s*\([^)]*\)\s*(->\s*[^;{]+)?;', text)]
    return (f'{len(bad)} of {counted} test inputs give a different result once the C functions this translation calls leave junk in the bytes of the return register '
            f'that their return type does not use. The C sets only: ' + ', '.join(f"`{f}` {rets[f]} bits" if rets[f] else f"`{f}` nothing (void)" for f in (wide or names)[:8])
            + '. Somewhere the translation reads more than that: declare each of these functions with exactly the C return type (a C `bool` or `char` is 8 bits, an `int` 32), '
            'also where it is called through a function pointer type, and widen the value in the Rust afterwards.')


def check(oracle, units, rec, src, work, mutants=8, seed=0, more_inputs=None, fuzz_always=True, last=None):
    work = Path(work)
    c = oracle['contract']
    patience.about(rec['key'])
    problem = contracts.abi_problem(c, src)
    if problem:
        return fail('abi', problem + f"\nRequired signature:\n{contracts.rust_signature(c)}")
    traps = os.environ.get('ANVIL_TRAPS', 'decl')
    if traps != '0':
        # Trap checks (facts.py, lint): read from the Rust against the function's fact card, without running it. Only
        # `decl` is in force (the owner, 31 December 2026: a return declared wider than the C's; 4 hits in 32,380
        # stored translations, all wrong declarations). The others stay off until the owner switches them on
        # (ANVIL_TRAPS=1: all of them; =0: none): a false refusal costs model calls.
        problem = trap_problem(units, rec, src, only=None if traps == '1' else {'decl'})
        if problem:
            return fail('trap', problem)
    prepare(oracle, units, rec, work)
    before = oracle
    moved = lambda: elsewhere(before, units, rec, work)
    oracle, unstable = settle(oracle, work)
    seen = {}
    exe, verdict, facts = build_candidate(oracle, units, rec, src, work, 'rs', seen=seen, role='translation')
    if verdict:
        return verdict
    problem = offset_problem(c, src, work)
    if problem:
        return fail('layout', problem)
    asked = sum(e != '~' for label in ('tune', 'held') for e in before[label + '_expected'])
    if unstable > asked * UNSTEADY:
        # The C took back more than a tenth of its answers: it is no judge of this function, and no translation can be shown
        # right or wrong against it (`rdseed_long` returns a hardware random number and cost 15 model calls; A-OR1).
        left = [sum(e != '~' for e in oracle[label + '_expected']) for label in ('tune', 'held')]
        return Verdict(verdict='pass', stage='done', feedback='', stats=dict(tune=left[0], held=left[1], extra=0, shaped=0, fuzzed=0, mutants=0, killed=0, strong=False,
                       equivalent=0, duplicate=0, unstable=unstable, unsteady=True, raw_pointer_uses=len(re.findall(r'\*\s*(?:const|mut)\b', src)), lines=src.count('\n') + 1, **facts))
    n = len(oracle['tune'])
    got = run_driver(exe, work / 'tune.bin', work / 'tune.rs.out', n, timeout=180)
    counted, bad = compare(oracle['tune_expected'], got)
    if bad:
        exp, bad, back = confirm(exe, work / 'tune.bin', oracle['tune_expected'], got, bad, work, 180, moved=moved)
        oracle = dict(oracle, tune_expected=exp); unstable += back; counted -= back
    if bad:
        return fail('behaviour', f'{len(bad)} of {counted} test inputs give a different result than the C original.\n' + explain(oracle, work, bad, got),
                    failed=len(bad), of=counted)
    hn = len(oracle['held'])
    hgot = run_driver(exe, work / 'held.bin', work / 'held.rs.out', hn, timeout=180)
    hcount, hbad = compare(oracle['held_expected'], hgot)
    if hbad:
        exp, hbad, back = confirm(exe, work / 'held.bin', oracle['held_expected'], hgot, hbad, work, 180, moved=moved)
        oracle = dict(oracle, held_expected=exp); unstable += back; hcount -= back
    if hbad:
        return fail('held-out', f'The translation matches the visible tests but differs from the C original on {len(hbad)} of {hcount} hidden inputs. '
                    'Re-derive every branch, loop bound, comparison and integer width from the C source; do not special-case test values.',
                    failed=len(hbad), of=hcount)
    problem = junk_problem(oracle, units, rec, src, work)
    if problem:
        return fail('abi-run', problem)
    # The same inputs in other pointer shapes. Every function has to pass these, not only one whose tests look weak: a
    # translation that did not know a field's offset found it by searching the record for a list that points to itself.
    shaped = reshape(oracle, units, rec, src, work)
    if shaped:
        (work / 'shapes.bin').write_bytes((work / 'extra.bin').read_bytes())
        got = run_driver(exe, work / 'shapes.bin', work / 'shapes.rs.out', len(shaped[0]), timeout=300)
        scount, sbad = compare(shaped[1], got)
        if sbad:
            exp, sbad, back = confirm(exe, work / 'shapes.bin', shaped[1], got, sbad, work, moved=moved)
            shaped = (shaped[0], exp); unstable += back; scount -= back
        if sbad:
            (work / 'tune.bin').write_bytes((work / 'shapes.bin').read_bytes())
            return fail('behaviour', f'{len(sbad)} of {scount} inputs with a NULL, a self-reference or a second object behind a pointer give a different result than the C original.\n'
                        + explain(dict(oracle, tune_expected=shaped[1]), work, sbad, got), failed=len(sbad), of=scount)
    killed, tried, alive, same = mutation_score(oracle, units, rec, src, work, mutants, seed, seen)
    extra = {}
    tiers = (augment, reshape, reach, across) if shaped else (augment, reach, across)
    if c.get('world') and os.environ.get('ANVIL_VARY', '1') != '0':      # 0.6.5, A-GEN1: after the fuzzers, whose finds it asks again
        tiers = (*tiers, vary)
    # 0.6.6: real states on top of generated inputs, where the function was recorded. Off unless ANVIL_RECORDED=1: on 200
    # verified and 150 weak results it refused nothing and told 3 more damaged copies of 2,403, which is noise
    # (evidence/anvil-real/results.txt). The recordings earn their keep as the only inputs of a function (world+real).
    if c.get('world') and not c.get('real') and os.environ.get('ANVIL_RECORDED', '0') == '1':
        tiers = (*tiers, recorded)
    # 0.7.1 (smatch.py): inputs made with the values a checker saw callers pass, on top of everything else and after it:
    # the test's own inputs and every stage above stay exactly what they are without them. ANVIL_SMATCH=0: off.
    if c.get('known') and not c.get('variant', '').endswith('+known') and os.environ.get('ANVIL_SMATCH', '1') != '0':
        tiers = (*tiers, known)
    deep = {}      # what the C answered -> inputs it accepted: `vary` asks some of every answer again
    for label in ('tune', 'held'):
        for v, e in zip(oracle[label], oracle[label + '_expected']):
            if e != '~':
                deep.setdefault(e, []).append(bytes.fromhex(v))
    tiers = tiers if os.environ.get('ANVIL_ACROSS', '1') != '0' else tiers[:-1]
    if last:      # one more tier from the caller, shown the damaged copies still alive (telling.py: a model names values that tell them apart)
        tiers = (*tiers, last)
    before_last = None
    for tier in tiers:
        # New inputs: first around the constants the translation itself uses, then with other pointer shapes, then
        # wherever libFuzzer finds unvisited code in the C. The first two run for every result (0.5.6): a result whose
        # damaged copies were all caught had skipped them, and two verified functions were wrong on exactly these inputs
        # (`choose_sched_idle_rq` read a field at the wrong offset, `kstrtol_from_user` returned another error). The
        # fuzzer runs for every result too since 0.6.2 (`fuzz_always`): of 43 planted defects the checker accepted it refused 4,
        # four times as many generated inputs refused none, at about 3 seconds more per result (`evidence/anvil-controls/more-look.json`).
        if tier is reach and not fuzz_always and (strong(killed, tried, src) or not (alive or tried == 0)):
            break
        if tier is reshape:
            more = shaped
            (work / 'extra.bin').write_bytes((work / 'shapes.bin').read_bytes())
        elif tier is vary:
            more = vary(oracle, units, rec, src, work, deep)
        elif tier is last:
            before_last = (killed, len(alive))
            more = tier(oracle, units, rec, src, work, alive)
        else:
            more = tier(oracle, units, rec, src, work, more_inputs) if tier is augment and more_inputs else tier(oracle, units, rec, src, work)
        if not more:
            continue
        vecs, exp = more
        if tier is not vary:
            for v, e in zip(vecs, exp):
                if e != '~':
                    deep.setdefault(e, []).append(v)
        got = run_driver(exe, work / 'extra.bin', work / 'extra.rs.out', len(vecs), timeout=300)
        extra[tier.__name__], bad2 = compare(exp, got)
        if bad2:
            exp, bad2, back = confirm(exe, work / 'extra.bin', exp, got, bad2, work, moved=moved)
            unstable += back; extra[tier.__name__] -= back
        if bad2:
            keep(units, rec, oracle, [vecs[i] for i in bad2[:20]])
            (work / 'tune.bin').write_bytes((work / 'extra.bin').read_bytes())
            oracle = dict(oracle, tune_expected=exp)
            return fail('behaviour', f'{len(bad2)} of {extra[tier.__name__]} additional inputs give a different result than the C original.\n'
                        + explain(oracle, work, bad2, got), failed=len(bad2), of=extra[tier.__name__])
        left = []
        for k, m in alive:
            mexe, verdict, _ = build_candidate(oracle, units, rec, m, work, f'x{k}')
            told = compare(exp, run_driver(mexe, work / 'extra.bin', work / f'x{k}.out', len(vecs), timeout=60, patient=False))[1] if verdict is None else []
            if told:
                killed += 1
                if tier in (reach, across):      # the generated tiers make the same inputs every time; only the fuzzer's finds need keeping
                    keep(units, rec, oracle, [vecs[i] for i in told[:3]])
            else:
                left.append((k, m))
        alive = left
    # If the C took back more than half of its answers, what is left is no evidence, however well it matches.
    settled = unstable <= counted + hcount
    stats = dict(tune=counted, held=hcount, extra=extra.get('augment', 0), varied=extra.get('vary', 0), recorded=extra.get('recorded', 0), known=extra.get('known', 0), shaped=scount if shaped else 0, fuzzed=extra.get('reach', 0), across=extra.get('across', 0), mutants=tried, killed=killed, strong=settled and strong(killed, tried, src),
                 equivalent=same['translation'], duplicate=same['copy'], unstable=unstable,
                 raw_pointer_uses=len(re.findall(r'\*\s*(?:const|mut)\b', src)), lines=src.count('\n') + 1, **facts)
    if last:
        stats.update(last=extra.get(last.__name__, 0), last_before=before_last)
    if os.environ.get('ANVIL_SECOND', '0') == '1':      # off: see `second`
        stats['second'] = second(oracle, units, rec, src, work)
    return Verdict(verdict='pass', stage='done', feedback='', stats=stats)


def second(oracle, units, rec, src, work):
    """A report, never a refusal (0.6.8, A-MEM3): on how many of its inputs does the translation answer differently when
    the C around it is the same C compiled another way (the sanitized build)? Counted only where it differs in two runs
    while that C alone gives the stored answer in two runs. `amd_pmu_disable_event` read a C `bool` (one byte of the
    register) as 32 bits and agreed with the C as long as the compiler happened to clear the rest: 541 of 1,500 here.
    Not a refusal because the C itself reaches outside its objects in ways no build of it shows (a bit number outside
    the bitmap, memcmp of more bytes than are there): 7 right translations of 32,499 differ here too
    (evidence/anvil-mem/trial2-result.txt). None when it cannot be built.
    OFF unless ANVIL_SECOND=1: what it saw was an accident of one compilation. Since the sanitized build got
    -fmax-type-align=1 (A-MEM2) that build clears the register too, and the one real case counts 0
    (evidence/anvil-mem/adopt-check.txt). The fault itself (a C `bool` read as 32 bits) has to be found by reading the
    Rust's declarations against the C's, not by hoping a compiler leaves something behind."""
    from .oracle import SAN_ENV
    try:
        cl = _closure(oracle, units, rec, work)
        ok, _, _ = link(units, cl.objects('san'), ['-DSAN', *linkflags(oracle['contract']), work / 'drv.c', work / 'shim.c'], work / 'drv_second', work, 'san')
        if not ok:
            return None
        exe, verdict, _ = build_candidate(oracle, units, rec, src, work, 'second', variant='san')
        if verdict is not None:
            return None
        n = 0
        for label in ('tune', 'held'):
            exp = oracle[label + '_expected']; vec = work / f'{label}.bin'
            if not vec.exists() or not exp:
                continue
            ask = lambda e, tag: run_driver(e, vec, work / f'{label}.{tag}.out', len(exp), timeout=300, env=SAN_ENV)
            g1 = ask(exe, 's1')
            bad = [i for i, e in enumerate(exp) if e != '~' and g1[i] != e]
            if not bad:
                continue
            g2, c1, c2 = ask(exe, 's2'), ask(work / 'drv_second', 'c1'), ask(work / 'drv_second', 'c2')
            n += sum(g2[i] != exp[i] and c1[i] == exp[i] and c2[i] == exp[i] for i in bad)
        return n
    except Exception:
        return None


def strong(killed, tried, src):
    """Did the test set prove it can tell this translation from a wrong one?"""
    if tried >= 4:
        return killed / tried >= 0.6
    if tried >= 1:
        return killed == tried
    # declarations of records are not behaviour: only the code counts
    code = re.sub(r'(?:#\[[^\]]*\]\s*)*(?:pub\s+)?(?:struct|union)\s+\w+\s*\{[^{}]*\}', '', src)
    return len([l for l in code.split('\n') if l.strip()]) <= 14      # nothing to damage in a one-line body: thousands of matching outputs are the evidence


KEPT = 300       # telling inputs kept per function


def _kept_file(units, rec, oracle, key=None):
    """Where the telling inputs of this function live: beside the object cache, named by the function and the exact shape
    of its inputs (another contract, another file: old inputs would mean something else)."""
    shape = {k: v for k, v in oracle['contract'].items() if k != 'known'}      # hints (smatch.py) change no input's shape: the same file with and without them
    ident = hashlib.sha256(((key or rec['key']) + '\0' + json.dumps(shape, sort_keys=True)).encode()).hexdigest()[:32]
    root = os.environ.get('ANVIL_KEPT')      # a trial keeps its finds apart from the store's
    return (Path(root) if root else Path(units.cache).parent / 'kept-inputs') / ident[:2] / (ident + '.txt')


def kept(units, rec, oracle):
    """Inputs that once told a translation or a damaged copy of this function from the C (0.6.2). The fuzzer does not find
    the same inputs twice, so a defect it showed in one run passed in the next; what it found is now asked every time,
    and a verdict can only become stricter."""
    out = []
    for key in (rec['key'], *rec.get('was', [])):      # `was`: the keys this function had while it was stored twice
        try:
            out += [v for v in (bytes.fromhex(l) for l in _kept_file(units, rec, oracle, key).read_text().split()) if v not in out]
        except (OSError, ValueError):
            pass
    return out


def keep(units, rec, oracle, inputs):
    """Add telling inputs (newest stay when there are more than KEPT). Never raises: losing one costs a later find, nothing else."""
    if not inputs:
        return
    try:
        p = _kept_file(units, rec, oracle)
        have = [l for l in (p.read_text().split() if p.exists() else [])]
        for v in inputs:
            h = v.hex()
            if h not in have:
                have.append(h)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(f'.{os.getpid()}.tmp')
        tmp.write_text('\n'.join(have[-KEPT:]) + '\n'); os.replace(tmp, p)
    except OSError:
        pass


def augment(oracle, units, rec, src, work, n=EXTRA):
    """Extra inputs: the telling ones kept for this function, then new ones built around the candidate's own constants, with
    the C's answers. None if the C cannot be consulted."""
    from . import vectors as vec
    vs, _ = vec.make(oracle['contract'], src, rec['key'] + ':extra', tune=n, held=0)
    seen = set(oracle['tune']) | set(oracle['held'])
    first = [v for v in dict.fromkeys(kept(units, rec, oracle)) if v.hex() not in seen]
    seen |= {v.hex() for v in first}
    return _answered(first + [v for v in vs if v.hex() not in seen], _closure(oracle, units, rec, work), work)


def vary(oracle, units, rec, src, work, deep=()):
    """Inputs that test more (0.6.5, A-GEN1), with the C's answers: the inputs that made the C call something, again with
    the preempt counter at 0 and at 1; counters at the values where one step reaches zero; varied bytes where the
    contract names none; NULL for an argument itself."""
    seen = set(oracle['tune']) | set(oracle['held'])
    return _answered([v for v in vectors.varied(oracle['contract'], src, rec['key'], deep) if v.hex() not in seen], _closure(oracle, units, rec, work), work)


def recorded(oracle, units, rec, src, work):
    """Calls recorded in a booted kernel (0.6.6, real.py) as inputs, with the C's answers, for a function whose own inputs
    are generated ones: real states on top of them. Nothing if it was never recorded or its objects are no longer those
    that were read. A recording on which the C stops is an input like any the C refuses."""
    from . import real
    c = oracle['contract']
    got = real.load(units.cache.parent, rec['key'])
    images = real.images(c, got) if got else []
    if not images:
        return None
    seen = set(oracle['tune']) | set(oracle['held'])
    vs = [v for v in vectors.real(c, src, rec['key'], images, tune=24, held=0)[0] if v.hex() not in seen]
    return _answered(vs, _closure(oracle, units, rec, work), work) if vs else None


KNOWN = 800      # about half of them carry the values (smatch.HALF), the rest are as generated


def known(oracle, units, rec, src, work):
    """Inputs whose named integers, fields and pointers take the values Smatch saw callers pass (hints, unproven), with the
    C's answers. The C is the judge of each: one it refuses does not count, as with any input."""
    from . import smatch
    seen = set(oracle['tune']) | set(oracle['held'])
    vs = [v for v in smatch.only(oracle['contract'], src, rec['key'] + ':known-more', tune=KNOWN, held=0)[0] if v.hex() not in seen]
    return _answered(vs, _closure(oracle, units, rec, work), work) if vs else None


def reshape(oracle, units, rec, src, work):
    """Inputs the C accepts, with a pointer or two changed to NULL, to the record itself or to a chain of two."""
    good = [bytes.fromhex(v) for v, e in zip(oracle['tune'], oracle['tune_expected']) if e != '~']
    return _answered(vectors.shapes(oracle['contract'], good, rec['key']), _closure(oracle, units, rec, work), work)


def reach(oracle, units, rec, src, work):
    """Extra inputs that take the C into code none of the others reached, with its answers."""
    from . import fuzz
    cl = _closure(oracle, units, rec, work)
    return _answered(fuzz.explore(oracle, cl, work), cl, work)


def across(oracle, units, rec, src, work):
    """Extra inputs that take the TRANSLATION into code none of the others reached, with the C's answers (0.6.3, owner's
    choice of 29 December 2026). `reach` lets the fuzzer explore the C; a defect that exists only in the Rust (a value
    that saturates where the C wraps, a branch the C does not have) is a branch and a comparison of the Rust alone, and
    only a fuzzer that watches the Rust works towards it."""
    from . import fuzz
    work = Path(work)
    drv = fuzz.driver(work)
    if drv is None:
        return None
    try:
        exe, verdict, _ = build_candidate(oracle, units, rec, src, work, 'fz', flags=fuzz.RUST_COVERAGE, fuzzer=drv)
    except Transient:
        return None
    if verdict is not None:
        return None
    return _answered(fuzz.hunt(oracle, exe, work, 'corpus-rs'), _closure(oracle, units, rec, work), work)


def _closure(oracle, units, rec, work):
    from .oracle import Closure
    cl = Closure(units, rec, work)
    cl.names, cl.shims, cl.traps = list(oracle['units']), list(oracle['shims']), list(oracle['traps'])
    cl.expose = tuple(oracle['expose']) if oracle.get('expose') else None
    cl.flags = linkflags(oracle['contract'])
    return cl


def _answered(vs, cl, work):
    """(inputs, what the C says to each); leaves them in extra.bin."""
    from .oracle import expected, SAN_ENV
    if not vs:
        return None
    ok, undef, err = link(cl.units, cl.objects('san'), ['-DSAN', *cl.flags, work / 'drv.c', work / 'shim.c'], work / 'drv_san', work, 'san')
    if not ok:
        return None
    (work / 'extra.bin').write_bytes(vectors.pack(vs))
    # 0.7.6: one input without an answer is struck (`expected` gives '~' for it) and the rest is asked from the next one on
    plain, lost = answers(work / 'drv_c', vs, work, 'extra.c', 300, file=work / 'extra.bin')
    san, lost2 = answers(work / 'drv_san', vs, work, 'extra.san', 600, env=SAN_ENV, file=work / 'extra.bin')
    if max(lost, lost2) >= LOST_MAX:
        # Cut off by the clock, not by the function (every input has its own limit). Until 0.6.2 the whole row had one minute;
        # on a busy machine the rest of the inputs then counted as "outside the contract" and a wrong translation passed
        # for lack of inputs (`do_vmi_align_munmap`: 105 of 811 differ, accepted in one run of five).
        raise Transient('the C driver did not answer every extra input')
    return vs, expected(plain, san)


# ---- does the test set have teeth? ----------------------------------------------
# A pattern is found in the text with comments and strings blanked, then applied to the matched piece alone: so it may
# look around only with negative assertions, and whatever context it needs it has to match and put back.
LEFT = r'([\w)\]]\s*)'        # the left operand of a binary operator; `&x` and `|x|` have none
TAIL = r'(?m)^([ \t]+)([^\n;{}]*[^\n;{},\s])([ \t]*\n[ \t]*\})'     # the last expression of a block: a value without `return`
MUTATIONS = [(r'(?<![<>=!+\-*/&|^])<(?![<=])', '<='), (r'<=', '<'), (r'(?<![<>=!\-])>(?![>=])', '>='), (r'>=', '>'), (r'==', '!='), (r'!=', '=='),
             (r'\bwrapping_add\b', 'wrapping_sub'), (r'\bwrapping_sub\b', 'wrapping_add'), (r'(?<![&])&&(?![&])', '||'), (r'\|\|', '&&'),
             (r'<<', '>>'), (r'>>', '<<'), (r'(?<![\w.])1(?![\w.])', '2'), (r'(?<![\w.])0(?![\w.x])', '1'), (r'\+ 1\b', '+ 2'), (r'- 1\b', '- 2'),
             (r'\bbreak\b', 'continue'), (r'\breturn\s+([^;]+);', r'return Default::default();'),
             # bit operations and their assignments (the earlier `&` pattern could only match a reference before a parenthesis)
             (LEFT + r'&(?![&=])', r'\1|'), (LEFT + r'\|(?![|=])', r'\1&'), (r'\^(?!=)', '|'), (r'\|=', '&='), (r'(?<!&)&=', '|='), (r'\^=', '|='),
             (r'(?<![\w)\]])!(?![=!])', ''),
             # plain arithmetic, where the translator knew it cannot overflow
             (LEFT + r'\+(?![+=])', r'\1-'), (LEFT + r'-(?![-=>])', r'\1+'), (r'\+=', '-='), (r'-=', '+='),
             (r'\bfetch_or\b', 'fetch_and'), (r'\bfetch_and\b', 'fetch_or'), (r'\bfetch_xor\b', 'fetch_or'), (r'\bfetch_add\b', 'fetch_sub'), (r'\bfetch_sub\b', 'fetch_add'),
             (TAIL, r'\1!(\2)\3'), (TAIL, r'\1(\2).wrapping_add(1)\3')]
# A statement that stands on its own line and does something (a call, a store, an assembly block) is left out. The commonest
# shape of a translated kernel helper is one call passed down through empty wrappers: no operator, so nothing else damages it.
DROPPED = r'(?m)^[ \t]*+(?!let\b|return\b|break\b|continue\b|const\b|static\b|use\b|type\b|extern\b)(?:[\w:]+!?[ \t]*\([^;{}]*\)|\(?\*?[^;{}\n=<>!]*[^;{}\n=<>!+\-*/&|^%][ \t]*(?:[+\-*/&|^%]|<<|>>)?=[^=;{}][^;{}]*)[ \t]*;[ \t]*$'
# Assembly is text in a string, which is otherwise left alone. Only instructions with an equally typed opposite are swapped.
ASM = re.compile(r'\basm!\s*\((?:[^()"]|"(?:[^"\\]|\\.)*"|\((?:[^()"]|"(?:[^"\\]|\\.)*"|\([^()"]*\))*\))*\)')
ASM_SWAP = {'or': 'and', 'and': 'or', 'xor': 'or', 'add': 'sub', 'sub': 'add', 'inc': 'dec', 'dec': 'inc', 'bts': 'btr', 'btr': 'bts', 'btc': 'bts',
            'shl': 'shr', 'shr': 'shl', 'xadd': 'xchg', 'neg': 'not', 'not': 'neg'}
ASM_OP = re.compile(r'(?<![\w%{}\[])(' + '|'.join(ASM_SWAP) + r')([bwlq]?)(?=[ \t]+[\w\[{%$])')
POOL = 8      # mutation_score looks at up to POOL times as many copies as it wants to count: most may be the same program


def mutants_of(src, n, seed, limit=None):
    """Up to `limit` (3n if not given) single-edit variants of the candidate, never inside the signature line, comments or strings."""
    rng = random.Random(seed)
    body_start = src.find('{', src.find('fn '))
    spots = []
    masked = re.sub(r'//[^\n]*|/\*.*?\*/|"(?:[^"\\]|\\.)*"', lambda m: re.sub(r'[^\n]', ' ', m.group()), src, flags=re.S)
    for pat, rep in MUTATIONS:
        for m in re.finditer(pat, masked):
            if m.start() > body_start:
                spots.append((m.start(), m.end(), pat, rep))
    blocks = list(ASM.finditer(src))
    for m in re.finditer(DROPPED, masked):
        if m.start() > body_start and not any(b.start() < m.start() < b.end() for b in blocks):     # an operand line of asm! is no statement
            spots.append((m.start(), m.end(), None, ''))
    for block in blocks:
        for text in re.finditer(r'"(?:[^"\\]|\\.)*"', block.group()):
            for m in ASM_OP.finditer(text.group()):
                a = block.start() + text.start() + m.start()
                if a > body_start:
                    spots.append((a, a + len(m.group()), ASM_OP.pattern.split('(?=')[0], ASM_SWAP[m.group(1)] + r'\2'))
    rng.shuffle(spots)
    out, seen = [], set()
    for a, b, pat, rep in spots:
        new = src[:a] + (re.sub(pat, rep, src[a:b], count=1) if pat else rep) + src[b:]
        if new != src and new not in seen:
            seen.add(new); out.append(new)
        if len(out) >= (limit or n * 3):
            break
    return out


def mutation_score(oracle, units, rec, src, work, want, seed, seen=None):
    """Count how many compilable damaged copies the visible+hidden tests reject.

    Only a different program can test the tests. A copy that compiles to the very object code of the translation (the
    edit fell into code that does nothing here: a stubbed-out hook, an `if false` block, an unused value) or of an earlier
    copy is skipped, and counted in the fourth result by the role of the program it repeats."""
    killed = tried = 0
    alive = []
    same = dict(translation=0, copy=0)
    n, hn = len(oracle['tune']), len(oracle['held'])
    for k, m in enumerate(mutants_of(src, want, seed, limit=want * POOL)):
        if tried >= want:
            break
        try:
            exe, verdict, _ = build_candidate(oracle, units, rec, m, work, f'm{k}', seen=seen)
            if verdict:      # does not compile or link, or is a program already looked at: not a meaningful mutant
                if verdict['stage'] == 'same-code':
                    same[verdict['feedback']] += 1
                continue
            tried += 1
            got = run_driver(exe, work / 'tune.bin', work / f'm{k}.out', n, timeout=60, patient=False)
            if compare(oracle['tune_expected'], got)[1]:
                killed += 1
                continue
            got = run_driver(exe, work / 'held.bin', work / f'm{k}.out', hn, timeout=60, patient=False)
            if compare(oracle['held_expected'], got)[1]:
                killed += 1
            else:
                alive.append((k, m))
        finally:
            # a static library is megabytes; many more copies are looked at than before, and the scratch folder may be RAM
            for f in (f'm{k}.rs', f'libm{k}.a', f'libm{k}2.a', f'm{k}_entry.c', f'drv_m{k}', f'm{k}.out'):
                (work / f).unlink(missing_ok=True)
    return killed, tried, alive, same
