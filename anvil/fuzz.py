# SPDX-License-Identifier: GPL-2.0-only
"""Inputs that reach code the generated ones never did.

Random values do not make a valid zstd frame or a string that passes three checks in a row. libFuzzer watches which
branches of the original C an input takes and which constants it is compared with, and works towards the rest. It runs on
the C alone, starts from the inputs the function already has, and its finds are then answered by the C like any other input
(`oracle.expected`: plain and sanitized run must agree). Only functions still called weak get here."""
import hashlib
from pathlib import Path
from . import vectors
from .oracle import link
from .proc import run

# The count of runs is the limit, the clock only a guard (0.6.2). With the clock as the limit a busy machine got fewer inputs
# than an idle one, and since the fuzzer now runs for every result the verdict must not depend on that.
SECONDS, RUNS, SEEDS, KEEP = 45, 150_000, 400, 3000


# The translation compiled so that libFuzzer sees its branches and comparisons too (what cargo-fuzz passes to rustc).
RUST_COVERAGE = ['-C', 'passes=sancov-module', '-C', 'llvm-args=-sanitizer-coverage-level=4', '-C', 'llvm-args=-sanitizer-coverage-inline-8bit-counters',
                 '-C', 'llvm-args=-sanitizer-coverage-pc-table', '-C', 'llvm-args=-sanitizer-coverage-trace-compares']


def driver(work):
    """The driver compiled for libFuzzer, or None."""
    obj = Path(work) / 'drv_fuzz.o'
    if obj.exists():
        return obj
    r = run(['clang', '-O1', '-w', '-DFUZZ', '-c', '-o', obj, Path(work) / 'drv.c'], timeout=120)       # uninstrumented: the driver's own branches are no goal
    return obj if r.ok else None


def explore(oracle, cl, work, seconds=None):
    """New inputs for this function as byte strings, or [] when it cannot be fuzzed. `cl` is its Closure."""
    work = Path(work)
    obj, exe = driver(work), work / 'drv_fuzz'
    if obj is None:
        return []
    ok, _, _ = link(cl.units, cl.objects('fuzz'), [*cl.flags, obj, work / 'shim.c'], exe, work, 'fuzz')
    if not ok:
        return []
    return hunt(oracle, exe, work, 'corpus', seconds)


def hunt(oracle, exe, work, name, seconds=None):
    """Run a libFuzzer program built from the driver; its finds as byte strings. The program decides whose branches count:
    the C's (`explore`) or the translation's (check.across)."""
    from . import patience
    import time as _t
    grow = patience.factor(SECONDS) if seconds is None else 1      # the long pass: clock and count of runs grow together
    seconds = patience.limit(SECONDS) if seconds is None else seconds
    corpus = Path(work) / name
    corpus.mkdir(exist_ok=True)
    good = [v for v, e in zip(oracle['tune'], oracle['tune_expected']) if e != '~']
    known = set()
    seeds = [bytes.fromhex(v) for v in good[::max(1, len(good) // SEEDS)][:SEEDS]]
    for b in seeds + vectors.shapes(oracle['contract'], seeds, 'fuzz', SEEDS):
        name = hashlib.sha1(b).hexdigest(); known.add(name)
        (corpus / name).write_bytes(b)
    size = max(map(len, seeds), default=8) + 4 + sum(len(p['ptrs']) for p in oracle['contract']['params'] if p['role'] == 'rec')
    t0 = _t.time()
    run([exe, f'-max_total_time={seconds}', f'-runs={RUNS * grow}', '-seed=1', f'-max_len={max(size, 8)}', '-len_control=0', '-reduce_inputs=0', '-timeout=0',
         '-rss_limit_mb=1024', '-use_value_profile=1', '-print_final_stats=0', '-verbosity=0', '-close_fd_mask=3',
         *(f'-handle_{s}=0' for s in ('segv', 'bus', 'abrt', 'ill', 'fpe')), corpus], timeout=seconds + 30, cwd=work)
    if patience.seconds() and seconds >= patience.seconds() and _t.time() - t0 >= seconds:
        patience.hang('hunt', f'{Path(str(exe)).name}, corpus {name}', _t.time() - t0)      # written down; what it found still counts
    found = sorted((p for p in corpus.iterdir() if p.name not in known), key=lambda p: p.name)
    old = set(oracle['tune']) | set(oracle['held'])
    out = [b for b in (p.read_bytes() for p in found) if b and b.hex() not in old]
    return out[::max(1, -(-len(out) // KEEP))]
