#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""A-GEN1: for every A-PRE1 suspect, does the C reach its reschedule call on any stored input when the preempt counter is put
at 0 or 1? Compares the C's answer with the counter at 0 / 1 against the same input with "no reschedule needed" (bit 31).
    PROCS=28 python3 -B evidence/anvil-gen/reach.py OUT.json     Reads the store only. Written with AI assistance (Claude)."""
import json, multiprocessing as mp, os, sys, tempfile, re
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from anvil import check, census, vectors, oracle as O
from anvil.pipeline import load_config
from anvil.store import Store
OUT = ROOT / 'out/anvil'; G = {}


def one(key):
    if not G:
        cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
        G.update(units=O.Units(corpus, OUT / 'objcache'), store=Store(OUT / 'state'), fns={f['key']: f for f in census.load(corpus)})
    r = dict(key=key)
    try:
        it = G['store'].item(key); rec = G['fns'][key]; o = G['store'].get_json(it['data']['oracle']); c = o['contract']
        src = G['store'].get(it['data']['result']['rust']).decode()
        code = re.sub(r'//[^\n]*|/\*.*?\*/', '', src, flags=re.S)
        r['rust_lowers'] = len(re.findall(r'__preempt_count[^;]*;[^;]*(?:wrapping_sub|fetch_sub|-=|dec)', code)) + len(re.findall(r'(?:dec|sub)[lq]?\s[^"]*__preempt_count|__preempt_count[^"\n]*"[^)]*\bdec', code))
        good = [(bytes.fromhex(v), e) for l in ('tune', 'held') for v, e in zip(o[l], o[l + '_expected']) if e != '~']
        r.update(state=it['state'], accepted=len(good), answers=len({e for _, e in good}), called=sum(' calls=0:' not in e for _, e in good))
        good = good[:600]
        with tempfile.TemporaryDirectory(dir=os.environ.get('ANVIL_SCRATCH') or '/tmp') as T:
            w = Path(T) / 'w'; check.prepare(o, G['units'], rec, w); cl = check._closure(o, G['units'], rec, w)
            vs = [vectors.end(c, v, count=k) for v, _ in good for k in (1, 3, 2, 4)]      # 0, 0 with the top bit, 1, 1 with the top bit
            _, exp = check._answered(vs, cl, w)
        n = len(good)
        r['zero_tells'] = sum(exp[4 * i] != exp[4 * i + 1] and '~' not in (exp[4 * i], exp[4 * i + 1]) for i in range(n))
        r['one_tells'] = sum(exp[4 * i + 2] != exp[4 * i + 3] and '~' not in (exp[4 * i + 2], exp[4 * i + 3]) for i in range(n))
        r['taken_back'] = sum(e == '~' for e in exp); r['asked'] = len(exp)
    except Exception as e:
        r['error'] = f'{type(e).__name__}: {e}'[:300]
    return r


if __name__ == '__main__':
    keys = [r['key'] for r in json.loads((OUT.resolve().parent.parent / 'evidence/anvil-address/preempt.json').read_text()) if not r['check'] and r.get('c_calls_it')]
    rows = []
    with mp.get_context('spawn').Pool(int(os.environ.get('PROCS', 3))) as pool:
        for r in pool.imap_unordered(one, keys):
            rows.append(r); print(r, flush=True)
    Path(sys.argv[1]).write_text(json.dumps(rows, indent=1))
    ok = [r for r in rows if 'error' not in r]
    print(dict(suspects=len(rows), errors=len(rows) - len(ok), c_reaches_the_call=sum(1 for r in ok if r['zero_tells'] or r['one_tells']), never=sum(1 for r in ok if not r['zero_tells'] and not r['one_tells'])))
