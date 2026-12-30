#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""A-WORLD2, the look at the reasons: why can the C of a set-aside function not be run on generated inputs?
For N functions of the set-aside pile the oracle is built again (nothing is stored); the reason is kept, and where the
reason is "no input under which the C runs cleanly" up to four failing inputs are run alone in the sanitized C with its
report switched on: which kind of fault, at what kind of address, in which function.
    PROCS=8 python3 -B evidence/anvil-world2/causes.py OUT.json N [KEYS_FILE]      (repository root; reads the store only)
Written with AI assistance (Claude)."""
import collections, hashlib, json, multiprocessing as mp, os, re, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from anvil import census, oracle as O, pool
from anvil.pipeline import load_config
OUT = ROOT / 'out/anvil'; G = {}

# The driver that this look builds prints, in the mode that runs one input alone, where every object lies before the
# call, and on a fault the address, the instruction and where `run_one` was loaded (to name the function from `nm`).
ZONES = 'if(verbose){for(int i_=0;i_<zc;i_++)fprintf(o,"ZONE %llx %zu %s\\n",(unsigned long long)(uint64_t)Z[i_].b,Z[i_].n,Z[i_].nm);fprintf(o,"BASE %llx\\n",(unsigned long long)(uint64_t)(void*)run_one);fflush(o);}'
FAULT = '{ucontext_t*u_=uc;fprintf(stdout,"\\nFAULT sig=%d code=%d addr=%llx pc=%llx\\n",s,si->si_code,(unsigned long long)(uint64_t)si->si_addr,(unsigned long long)u_->uc_mcontext.gregs[REG_RIP]);}'
_generate = O.generate


def generate(c, sym):
    src = _generate(c, sym)
    if '  prepare_nodes();' in src and 'on_show' in src:
        src = src.replace('  prepare_nodes();', '  prepare_nodes();' + ZONES, 1)
        src = src.replace('tsc(1);fflush(stdout);signal(s,SIG_DFL);raise(s);_exit(99);}', FAULT + 'tsc(1);fflush(stdout);signal(s,SIG_DFL);raise(s);_exit(99);}', 1)
        room, front = int(os.environ.get('ROOM', 0)), int(os.environ.get('FRONT', 0))      # a trial: spare bytes (zeros) behind and before every object the test makes
        if room or front:      # only the sanitized build is changed: enough to see whether the C then runs cleanly, not a contract
            x = '{size_t all=cap+2*GUARD+shift;b->raw=area(all);__asan_unpoison_memory_region(b->raw,all);memset(b->raw,0xC3,all);b->base=b->raw+GUARD+shift;'
            y = '__asan_poison_memory_region(b->raw,GUARD+shift);__asan_poison_memory_region(b->base+cap,GUARD);if(cap)__asan_unpoison_memory_region(b->base,cap);}'
            assert x in src and y in src, 'the driver allocates otherwise now'
            src = src.replace(x, f'{{size_t room={room},front={front};size_t all=cap+room+front+2*GUARD+shift;b->raw=area(all);__asan_unpoison_memory_region(b->raw,all);memset(b->raw,0xC3,all);b->base=b->raw+GUARD+shift+front;')
            src = src.replace(y, 'memset(b->base-front,0,front);memset(b->base+cap,0,room);__asan_poison_memory_region(b->raw,GUARD+shift);__asan_poison_memory_region(b->base+cap+room,GUARD);__asan_unpoison_memory_region(b->base-front,front+cap+room);}')
    return src


O.generate = generate
ENV = dict(os.environ, ASAN_OPTIONS='abort_on_error=0:detect_leaks=0:allocator_may_return_null=1:handle_segv=1:handle_sigill=1:handle_abort=1:symbolize=1:print_summary=1:detect_stack_use_after_return=0',
           UBSAN_OPTIONS='halt_on_error=1:print_stacktrace=1')


def near(addr, zones):
    """Where an address lies against the objects of the test: inside one, a little before or after one, or nowhere."""
    best = None
    for b, n, name in zones:
        d = 0 if b <= addr < b + n else addr - (b + n) + 1 if addr >= b + n else addr - b      # >0 after, <0 before
        if best is None or abs(d) < abs(best[0]):
            best = (d, addr - b, n, name)
    if best is None or abs(best[0]) > 4096:
        return 'far from every object', ''
    d, off, n, name = best
    kind = 'inside an object' if d == 0 else 'past the end of an object' if d > 0 else 'before the start of an object'
    return kind, f'{name} (size {n}) at offset {off}'


def names(exe):
    out = subprocess.run(['nm', '-n', '--defined-only', str(exe)], capture_output=True, text=True).stdout
    tab = [(int(l.split()[0], 16), l.split()[2]) for l in out.split('\n') if len(l.split()) == 3 and l.split()[1] in 'tT']
    return tab


def name_at(tab, off):
    import bisect
    i = bisect.bisect_right([a for a, _ in tab], off) - 1
    n = tab[i][1] if i >= 0 else '?'
    return n[3:] if n.startswith('kc_') else n


def fault(text, tab=()):
    """One record for a failed input: kind, address class, access, the function it happened in."""
    zones = [(int(a, 16), int(n), nm) for a, n, nm in re.findall(r'^ZONE ([0-9a-f]+) (\d+) (.*)$', text, re.M)]
    base = re.search(r'^BASE ([0-9a-f]+)$', text, re.M)
    slide = int(base.group(1), 16) - dict((n, a) for a, n in tab).get('run_one', 0) if base and tab else None
    m = re.search(r'ERROR: AddressSanitizer: ([\w-]+)(?: on (?:unknown )?address (0x[0-9a-f]+))?', text)
    u = re.search(r'runtime error: ([^\n]{0,80})', text)
    f = re.search(r'^FAULT sig=(\d+) code=(-?\d+) addr=([0-9a-f]+) pc=([0-9a-f]+)$', text, re.M)
    frames = [name_at(tab, int(o, 16)) for o in re.findall(r'#\d+ 0x[0-9a-f]+ +\([^)\n]*\+0x([0-9a-f]+)\)', text)] if tab else []
    frames += re.findall(r'#\d+ 0x[0-9a-f]+ in (\w+)', text)
    inside = [x for x in frames if x not in ('run_one', 'main', '?') and not x.startswith(('__asan', '__ubsan', '__sanitizer', '__interceptor'))][:3]
    if m:
        kind, addr = m.group(1), int(m.group(2), 16) if m.group(2) else None
    elif u:
        kind, addr = 'undefined: ' + re.sub(r'0x[0-9a-f]+|\d+', 'N', u.group(1)), None
    elif f:
        sig, addr = int(f.group(1)), int(f.group(3), 16)
        kind = {11: 'fault on an address', 4: 'instruction a process may not run', 5: 'trap', 7: 'bus error', 8: 'arithmetic fault'}.get(sig, f'signal {sig}')
        if slide is not None:
            inside = [name_at(tab, int(f.group(4), 16) - slide)]
        if sig == 11 and int(f.group(2)) == 128:
            addr = None; kind = 'fault on bytes that are no address'      # a general protection fault carries no address
    else:
        return None
    where, what = '', ''
    if addr is not None:
        if addr < 4096:
            where = 'NULL'
        elif addr < 1 << 20:
            where = 'small offset from NULL'
        elif zones:
            where, what = near(addr, zones)
        elif (addr >> 47) not in (0, 0x1ffff):
            where = 'no address'
    if 'address points to the zero page' in text:
        where = 'NULL'
    acc = re.search(r'caused by a (READ|WRITE)|^(READ|WRITE) of size', text, re.M)
    return dict(kind=kind, where=where, what=what, access=(acc.group(1) or acc.group(2)).lower() if acc else '', frames=inside)


def one(key):
    if not G:
        if os.environ.get('NOLIB'):
            no_libraries()
        cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
        G.update(units=O.Units(corpus, OUT / 'objcache'), fns={f['key']: f for f in census.load(corpus)})
    r = dict(key=key); t0 = time.time()
    with tempfile.TemporaryDirectory(dir=os.environ.get('ANVIL_SCRATCH') or '/tmp') as T:
        w = Path(T) / 'w'; w.mkdir()
        try:
            o = pool.make_oracle(G['units'], G['fns'][key], w, key)
            r['reason'] = 'ok now'; r['valid'] = o['stats']['tune_valid']
        except O.Unsupported as e:
            r['reason'] = str(e)[:300]
        except Exception as e:
            r['reason'] = f'error {type(e).__name__}: {e}'[:300]
        if r['reason'].startswith(O.NO_INPUTS):
            for vec, out in (('tune.bin', 'tune.san.out'), ('probe.bin', 'probe.out')):
                if (w / vec).exists() and (w / out).exists() and (w / 'drv_san').exists():
                    lines = (w / out).read_text().split('\n')
                    r['lines'] = dict(collections.Counter(l.split(' calls=')[0][:12] if l.startswith('!') else 'answer' for l in lines if l).most_common(6))
                    bad = [i for i, l in enumerate(lines) if l.startswith('!') and not l.startswith(('!sig 14', '!bug', '!lost'))][:4]
                    r['faults'] = []
                    tab = names(w / 'drv_san')
                    for i in bad:
                        try:
                            p = subprocess.run([str(w / 'drv_san'), str(w / vec), str(w / 'x'), str(i)], capture_output=True, text=True, errors='replace', timeout=30, env=ENV)
                            f = fault(p.stdout + '\n' + p.stderr, tab)
                            r['faults'].append(f or dict(kind='no report', where='', what='', access='', frames=[], rc=p.returncode, tail=(p.stderr or p.stdout)[-200:]))
                        except subprocess.TimeoutExpired:
                            r['faults'].append(dict(kind='hang', where='', what='', access='', frames=[]))
                    break
    r['secs'] = round(time.time() - t0, 1)
    return r


def cause(r):
    """(the pile a function goes on, the detail inside the pile)."""
    x = r['reason']
    if not x.startswith(O.NO_INPUTS):
        m = re.match(r'(\S+\.o) (does not compile for user space)', x)
        if m:
            return m.group(2), m.group(1)
        m = re.match(r'(needs linker symbol|needs|ambiguous|cannot resolve|state it does not name|reads or writes kernel state|world does not link|does not link|signature|sanitized build does not link)[: ]+(.*)', x)
        return (m.group(1), m.group(2)[:80]) if m else (re.sub(r':.*|\(.*', '', x).strip()[:60], '')
    fs = r.get('faults') or []
    if not fs:
        ln = r.get('lines') or {}
        return ('C never returns in time on any input', '') if ln.get('!sig 14') else ('no failing input looked at', json.dumps(ln)[:80])
    kind, where = collections.Counter((f['kind'], f['where']) for f in fs).most_common(1)[0][0]
    pick = [f for f in fs if (f['kind'], f['where']) == (kind, where)][0]
    top = (pick['frames'] or ['?'])[0]
    m = re.search(r"null pointer of type '([^']+)'", kind)
    if m or where in ('NULL', 'small offset from NULL') or 'null pointer' in kind:
        return 'reads through a pointer that is NULL', (m.group(1) if m else 'address near 0') + ' in ' + top
    if where in ('past the end of an object', 'before the start of an object'):
        return 'reaches ' + where, re.sub(r' at offset -?\d+', '', pick['what']) + ' in ' + top
    if kind == 'fault on bytes that are no address' or where == 'no address' or 'misaligned' in kind:
        return 'follows bytes that are no pointer', 'in ' + top
    if 'out of bounds' in kind or 'overflow' in kind:
        return 'index or access outside an array or object', kind[:70] + ' in ' + top
    return kind[:50] + (' / ' + where if where else ''), 'in ' + top


def table(rows):
    by, det = collections.Counter(), collections.defaultdict(collections.Counter)
    for r in rows:
        a, b = cause(r); by[a] += 1; det[a][b] += 1
    return [dict(cause=a, functions=n, most=det[a].most_common(8)) for a, n in by.most_common()]


def no_libraries():
    """A trial: calls into other files are recorded calls from the start, their code is never linked in."""
    from anvil import world
    def build_world(rec, units, work, fn_text, key=None):
        work = Path(work); work.mkdir(parents=True, exist_ok=True)
        reach = world.Reach(units.corpus, units.rows[rec['tu']], rec)
        for deep in (False, True):
            try:
                return O._world(rec, units, work, fn_text, key, reach, False, deep)
            except O.Unsupported as e:
                if deep or not str(e).startswith(O.NO_INPUTS):
                    raise
    O.build_world = build_world


if __name__ == '__main__':
    import sqlite3
    db = sqlite3.connect(f'file:{OUT}/state/anvil.sqlite?mode=ro', uri=True)
    keys = [k for (k,) in db.execute("select key from items where state in ('new','unsupported')")]
    db.close()
    keys = sorted(keys, key=lambda k: hashlib.sha256(('world2' + k).encode()).hexdigest())[:int(sys.argv[2])]
    if len(sys.argv) > 3:      # only these (one key a line): a second, closer look at some piles
        only = set(Path(sys.argv[3]).read_text().split('\n')); keys = [k for k in keys if k in only]
    rows = []; out = Path(sys.argv[1])
    with mp.get_context('spawn').Pool(int(os.environ.get('PROCS', 4))) as p:
        for i, r in enumerate(p.imap_unordered(one, keys), 1):
            rows.append(r); print(i, len(keys), r['key'], '|', *cause(r), '|', r['secs'], flush=True)
            if i % 20 == 0 or i == len(keys):
                out.write_text(json.dumps(dict(functions=len(rows), causes=table(rows), rows=rows), indent=1))
    for t in table(rows):
        print(f"{t['functions']:5d}  {t['cause']}")
        for d, n in t['most'][:5]:
            print(f"         {n:4d}  {d}")
