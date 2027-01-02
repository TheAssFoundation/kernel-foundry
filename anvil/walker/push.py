# SPDX-License-Identifier: GPL-2.0-only
from walk import *
def static_sites(exe):
    """Every place in the function, and in what it calls inside its unit, that says `I was here`."""
    out = run(['llvm-objdump', '-d', '--no-show-raw-insn', exe], timeout=120).out
    cur, site, call = None, collections.defaultdict(list), collections.defaultdict(set)
    lines = out.splitlines()
    for i, l in enumerate(lines):
        m = re.match(r'^[0-9a-f]+ <(.+)>:', l)
        if m: cur = m[1]; continue
        m = re.match(r'\s*([0-9a-f]+):\s+(call|jmp)\w*\s+0x[0-9a-f]+ <([^>+]+)(?:\+0x[0-9a-f]+)?>', l)
        if m and cur:
            if m[3] == '__sanitizer_cov_trace_pc_guard':
                nxt = next((re.match(r'\s*([0-9a-f]+):', x) for x in lines[i + 1:i + 4] if re.match(r'\s*([0-9a-f]+):', x)), None)
                site[cur].append(int(nxt[1], 16))
            elif m[3] != cur: call[cur].add(m[3])
    todo, seen = ['kc_' + FN], set()
    while todo:
        f = todo.pop()
        if f in seen or f not in site and f != 'kc_' + FN: continue
        seen.add(f); todo += call[f]
    return {a: f for f in seen for a in site[f]}
def parse(L):
    r = dict(raw=L, sites=set(), reads=[], cmps=[], stubs=[], user=[], end=None, objs=[], writes=[], line=[])
    for l in L[:-1] if L and L[-1][:1] not in 'DGZITBM' else L:      # a run that was killed ends in the middle of a line
        t = l.split(' '); k = t[0]
        try:
            if k == 'E': r['sites'].add(int(t[1], 16))
            elif k in 'Rw' and len(t) >= 5: r['reads'].append((t[2], int(t[3], 16), int(t[4], 16), int(t[1], 16), k))
            elif k == 'C': r['cmps'].append((int(t[2], 16), int(t[3], 16), int(t[4]), int(t[1], 16)))
            elif k == 'V': r['cmps'] += [(int(t[2], 16), int(x, 16), 8, int(t[1], 16)) for x in t[3:]]
            elif k == 'K': r['stubs'].append((t[1], int(t[2])))
            elif k == 'U': r['user'].append((int(t[-1]), t[2], int(t[3], 16), int(t[1], 16)))
            elif k == 'O': r['objs'].append(t[1])
        except (ValueError, IndexError):      # a line the run itself wrote over (`__change_page_attr`, 2 January 2027: '205f7e!37'): that line is lost, not the walk
            r['garbled'] = r.get('garbled', 0) + 1; continue
        if k in 'DGZITBM': r['end'] = l
    return r
TOKEN = 0x400000000000
MAP = {'vmemmap_base', 'page_offset_base', 'phys_base', 'physical_mask', 'sme_me_mask'}      # where memory lies: facts of the machine, not inputs
LIMIT = int(os.environ.get('WALK_SECONDS', 400))
PROCS = int(os.environ.get('WALK_PROCS', 3))
def mutations(plan, r, rng):
    """What this run looked at, set to something else. First what the lines compared: the value that makes both sides equal, and its
    neighbours. Then single bits of what an instruction tested without a comparison we see. Then answers, faults, arguments."""
    out, first = [], {}
    for o, off, v, ip, k in r['reads']:
        if o not in MAP: first.setdefault((o, off), v)
    if len(first) > 160: first = dict([*first.items()][:100] + [*first.items()][-60:])      # a long loop: how it began and where it was
    base = lambda o, off: [p for p in plan if not p.startswith(f'set {o} {off:x} ')]
    put = lambda o, off, size, x: out.append(base(o, off) + [f'set {o} {off:x} {size} {x & (256**size - 1):x}'])
    known = set()
    for a, b, size, ip in r['cmps']:
        for x, y in ((a, b), (b, a)):
            for (o, off), v in first.items():
                if v & (256**size - 1) == x and (x > 255 or size == 1 or v == x):
                    known.add((o, off))
                    for z in (y, y + 1, y - 1): put(o, off, size, z)
    for a, b, size, ip in r['cmps']:      # a comparison of something calculated: any input of the function may be behind it
        for (o, off), v in first.items():
            if (o, off) not in known and size >= 4: put(o, off, size, b); put(o, off, size, a)
    for (o, off), v in first.items():
        for x in (0, 0xff, 1, 2, 4, 8, 16, 32, 64, 128): put(o, off, 1, x)
        for x in (0, 1, 64, 2**32 - 1): put(o, off, 4, x)
        put(o, off, 8, 0)
    # a pointer that was read and never followed is only compared: give it the address of every place this run touched
    where = {}
    for l in r['raw']:
        if l.startswith('O '): _, o, x = l.split(' '); where[o] = int(x, 16)
    for (o, off), v in first.items():
        if TOKEN <= v < TOKEN * 2 and f'{o}.{off:x}' not in where:
            for (q, qo) in first:
                if q in where and (q, qo) != (o, off): put(o, off, 8, where[q] + qo)
    # a number the C makes an address of: the address of a page's memory, or a table entry that leads to it (present, writable; the same for a large page)
    late = {(o, off) for o, off, v, ip, k in r['reads'][-24:]} if (r['end'] or 'D')[0] in 'GZ' else set()
    for (o, off), v in first.items():
        if TOKEN <= v < TOKEN * 2 and off % 8 == 0 and (f'{o}.{off:x}' not in where or (o, off) in late):
            for x in ('@virt', '@pte 67', '@pte e7'): out.append(base(o, off) + [f'set {o} {off:x} 8 {x}'])
    for n, o, off, ip in r['user']: out.append(plan + [f'fault {n}'])
    for s, n in dict.fromkeys(r['stubs']):
        for x in ('new', *('%x' % x for x in (0, 1, 2**64 - 1, 2**64 - 14, 2**64 - 22))): out.append([p for p in plan if not p.startswith(f'ret {s} {n} ')] + [f'ret {s} {n} {x}'])
    nums = sorted({x for a, b, s_, _ in r['cmps'] for x in (a, b) if x < 2**32})[:20]
    sets, out = out, []
    for i, p in enumerate(rec['params']):
        rest = [q for q in plan if not q.startswith(f'arg {i} ')]
        if p['kind'] == 'ptr':
            for x in ('ptr 0', *(f'ptr {a:x}' for a in (0x8, 0x10, 0x20, 0x28, 0x30, 0x38)), '= 0', '= ffff800000000000', 'mem 0', *(f'same {j}{e}' for j in range(i) if rec['params'][j]['kind'] == 'ptr' for e in ('', ' + 4', ' + 8', ' + 40'))): out.append(rest + [f'arg {i} {x}'])
        else:
            for x in dict.fromkeys([0, 1, 0x7fffffff, 0xffffffff, *range(2, 13), 0x1000, 0x200000, *nums]): out.append(rest + [f'arg {i} = {x & (2**(p.get("bits") or 64) - 1):x}'])
    return out + sets      # the arguments first: there are few of them
EXE = W / 'walk'
def one(plan):
    L, rc = go(EXE, plan); r = parse(L); r['plan'] = plan
    return r
def slim(plan):
    r = one(plan); return dict(plan=plan, sites=r['sites'], end=r['end'], objs=r['objs'])
AGAIN = int(os.environ.get('WALK_AGAIN', 0))      # seconds for one more try of each single run the one-second clock ended; 0: no second try
def again(plan):
    L, rc = go(EXE, plan, AGAIN, 25000 * AGAIN); r = parse(L); r['plan'] = plan      # the count of steps grows with the clock
    return r
if __name__ == '__main__':
    exe, V, F = build(); S = Lines(exe); all_ = static_sites(exe); import dead; no = dead.dead(exe, all_); all_ = {a: f for a, f in all_.items() if a not in no}; print(len(no), 'places no instruction leads to'); rng = random.Random(1)
    start = START
    import multiprocessing as mp
    pool_, got, ends, runs, pages = [], set(), {}, 0, set()
    never, clocked = {}, []      # single runs that never ended, by the rule that ended them (clock: one second; steps: 25,000; full: a table); the plans of the first two
    def keep(r):
        global runs
        runs += 1
        if (r['end'] or 'T')[0] == 'T':
            why = ((r['end'] or 'T').split() + ['clock'])[1]; never[why] = never.get(why, 0) + 1      # a killed run left no last line: the clock
            if why in ('clock', 'steps') and len(clocked) < 2000: clocked.append(r['plan'])
        e = (r['end'] or 'none').split()[0:2] if (r['end'] or 'D')[0] != 'D' else ['D', '%x' % (int(r['end'].split()[1], 16) & (2**rec['ret'].get('bits', 64) - 1))] if r['end'] else ['lost']
        new = (r['sites'] & set(all_)) - got; key = tuple(e[:1] if e[0] == 'T' else e)      # whichever rule ended a run that never ends: one kind of end
        paged = {o for o in r['objs'] if o.startswith('mem:')} - pages      # memory behind a page or a table entry, reached for the first time: progress too
        if new or paged and len(pages) < 40 or key not in ends and (key[0] != 'D' or sum(k[0] == 'D' for k in ends) < 8):      # eight different answers are enough, places are what counts
            pages.update(paged); got.update(new); ends.setdefault(key, r['plan']); pool_.append(one(r['plan']) if 'raw' not in r else r)
    keep(one(start)); print('first run:', len(got), 'of', len(all_), 'places'); k = 0; t0 = time.time(); tried = set()
    slow = set()      # settings after which a run never ended: what holds one of them takes its turn last (handoff, step 3)
    with mp.Pool(PROCS) as mpool:
        last = 0
        while k < len(pool_) and time.time() - t0 < LIMIT and len(got) < len(all_) and k - last < 12:      # twelve in a row without a new place: enough
            before = len(got)
            # first what reached the newest places; a run that ended in a fault or a loop teaches less
            pool_[k:] = sorted(pool_[k:], key=lambda r: ((r['end'] or 'T')[0] in 'TZGI', len(r['plan'])))
            r = pool_[k]; k += 1
            ms = [m for m in mutations(r['plan'], r, rng) if tuple(sorted(m)) not in tried]
            ms.sort(key=lambda m: any(x in slow for x in m))      # stable: the others keep their order
            mine, cut = set(r['plan']), False
            for x in mpool.imap_unordered(slim, ms, chunksize=4):
                tried.add(tuple(sorted(x['plan']))); keep(x)
                if (x['end'] or 'T')[0] == 'T': slow.update(set(x['plan']) - mine)
                if time.time() - t0 > LIMIT or len(got) >= len(all_): cut = True; break      # a batch ends at the time limit, not after its last run
            if cut: mpool.terminate()
            if len(got) > before: last = k
            print('from run', k, 'of', len(pool_), ':', len(got), 'of', len(all_), 'places after', runs, 'runs,', round(time.time() - t0), 's', flush=True)
    # which rule ended the walk (owner's handoff of 2 January 2027, W1): a longer clock buys nothing if another rule ends it first
    ended = 'every place ran' if len(got) >= len(all_) else 'the clock' if time.time() - t0 >= LIMIT else 'twelve in a row without a new place' if k - last >= 12 else 'nothing left to try'
    in_hand = pool_[min(k, len(pool_)) - 1]['plan'] if pool_ else []
    # each single run the one-second clock or the count of steps ended, once more with WALK_AGAIN seconds and as many times the steps: if it returns, the rule was too short
    tried2 = back2 = new2 = 0
    if AGAIN and clocked:
        t1 = time.time(); seen2 = set()
        todo = [p for p in clocked if tuple(sorted(p)) not in seen2 and not seen2.add(tuple(sorted(p)))]
        with mp.Pool(PROCS) as mpool:
            for r in mpool.imap_unordered(again, todo):
                tried2 += 1      # counted, not kept: the report and the test run every plan with the one-second clock again
                if (r['end'] or 'T')[0] != 'T': back2 += 1; new2 += bool((r['sites'] & set(all_)) - got)
                if time.time() - t1 > LIMIT: mpool.terminate(); break      # the second tries get the walk's own time once more, not more
        print('second try with', AGAIN, 's:', tried2, 'of', len(todo), 'tried,', back2, 'ended,', new2, 'of them ran a place the walk had not reached')
    left = sorted(set(all_) - got)
    print('never reached:'); [print('  ', ' < '.join('%s:%d' % (f[0], f[2]) for f in S(a, True)[:4])) for a in left]
    print('ends:'); [print('  ', e, ' '.join('%s:%d' % (f[0], f[2]) for f in S(int(e[1], 16))[:2]) if e[0] in 'GZB' and len(e) > 1 else '', p) for e, p in ends.items()]
    json.dump([r['plan'] for r in pool_], open(W / 'plans.json', 'w'))
    json.dump(dict(places=len(all_), reached=len(got), runs=runs, seconds=round(time.time() - t0), dead=len(no), ended=ended, limit=LIMIT, never_ended=never, in_hand=in_hand,
                   again=dict(seconds=AGAIN, clocked=len(clocked), tried=tried2, ended=back2, new_place=new2), returned=[i for i, r in enumerate(pool_) if (r['end'] or 'T')[0] == 'D']), open(W / 'walk.json', 'w'))
