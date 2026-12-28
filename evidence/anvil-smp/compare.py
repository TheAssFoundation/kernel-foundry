#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""How many functions have different C when the kernel is built for several processors (corpus lab-smp) than for one (lab)?

For every function Anvil holds as verified or weak (judged against lab): is it in lab-smp at all, is its own text after
preprocessing the same, and is the text of everything it depends on (types, inline helpers, macros already expanded) the same?
Reads only. Usage: compare.py [--limit N] [--jobs N] OUT.json"""
import json, re, sqlite3, sys, collections, hashlib
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from anvil import census, context, oracle as oracles
OUT = ROOT / 'out/anvil'
_state = {}


def norm(text):
    text = re.sub(r'(?m)^#\s*\d+\s+"[^"]*".*$', '', text or '')            # line markers
    text = re.sub(r'__UNIQUE_ID_\w+|__compiletime_assert_\d+|__already_done\.\d+', 'ID', text)   # counters that move with anything
    return hashlib.sha256(re.sub(r'\s+', ' ', text).strip().encode()).hexdigest()


def side(name):
    if name not in _state:
        corpus = OUT / 'corpus' / name
        _state[name] = (corpus, oracles.Units(corpus, OUT / 'objcache'), {f['key']: f for f in census.load(corpus)})
    return _state[name]


def one(key):
    res = {}
    for name in ('lab', 'lab-smp'):
        corpus, units, fns = side(name)
        rec = fns.get(key)
        if rec is None:
            res[name] = None
            continue
        try:
            ctx = context.gather(corpus, units.rows[rec['tu']], rec)
            res[name] = (norm(ctx['pre']), norm(ctx['deps']), len(ctx['pre']))
        except Exception as e:
            res[name] = ('error', f'{type(e).__name__}: {e}'[:80], 0)
    a, b = res['lab'], res['lab-smp']
    if b is None:
        return key, 'not in lab-smp'
    if a is None or a[0] == 'error' or b[0] == 'error':
        return key, 'could not be read'
    if a[0] != b[0]:
        return key, 'own text differs'
    if a[1] != b[1]:
        return key, 'own text the same, what it depends on differs'
    return key, 'the same'


def main():
    args = sys.argv[1:]; limit = None; jobs = 8
    while args and args[0].startswith('--'):
        if args[0] == '--limit': limit = int(args[1])
        if args[0] == '--jobs': jobs = int(args[1])
        args = args[2:]
    c = sqlite3.connect(f'file:{OUT}/state/anvil.sqlite?mode=ro', uri=True)
    items = [(k, s) for k, s in c.execute("select key,state from items where state in ('verified','weak') order by key")]
    if limit:
        items = items[::max(1, len(items) // limit)][:limit]
    state = dict(items)
    table = collections.defaultdict(collections.Counter); ex = collections.defaultdict(list); rows = {}
    with ProcessPoolExecutor(jobs) as pool:
        for key, verdict in pool.map(one, [k for k, _ in items], chunksize=50):
            table[state[key]][verdict] += 1; rows[key] = verdict
            if len(ex[verdict]) < 12:
                ex[verdict].append(key)
    fl = {f['key'] for f in census.load(OUT / 'corpus/lab')}; fs = {f['key'] for f in census.load(OUT / 'corpus/lab-smp')}
    out = dict(compared=len(items), by_state={s: dict(t) for s, t in table.items()}, examples=dict(ex),
               census=dict(lab=len(fl), lab_smp=len(fs), only_in_lab=len(fl - fs), only_in_lab_smp=len(fs - fl)), verdicts=rows)
    Path(args[0]).write_text(json.dumps(out, indent=1, sort_keys=True))
    print(json.dumps({k: v for k, v in out.items() if k != 'verdicts'}, indent=1, sort_keys=True))


if __name__ == '__main__':
    main()
