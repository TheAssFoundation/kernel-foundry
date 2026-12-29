# SPDX-License-Identifier: GPL-2.0-only
"""29 Dec 2026, A-CHK3: which side wavers? The extra inputs of the checker (the same every run), the C asked R times and
the Rust asked R times. usage: waver.py OUT.json R  < lines of JSON {key, rust (text)}   (from the repo root)"""
import json, sys, os, tempfile, multiprocessing as mp
from pathlib import Path
sys.dont_write_bytecode = True; sys.path.insert(0, '.')
from anvil import check, census, oracle as O
from anvil.store import Store
OUT = Path('out/anvil'); W = '/tmp/opencode/waver'; R = int(sys.argv[2]); G = {}
def one(job):
    key, rust = job
    if not G:
        G.update(units=O.Units(OUT / 'corpus/lab', OUT / 'objcache'), store=Store(OUT / 'state'), fns={f['key']: f for f in census.load(OUT / 'corpus/lab')})
    rec = G['fns'][key]; o = G['store'].get_json(G['store'].item(key)['data']['oracle'])
    with tempfile.TemporaryDirectory(dir=W) as T:
        os.environ['ANVIL_SCRATCH'] = T; w = Path(T) / 'w'; w.mkdir()
        try:
            check.prepare(o, G['units'], rec, w)
            exe, v, _ = check.build_candidate(o, G['units'], rec, rust, w, 'rs', role='translation')
            if v: return dict(key=key, error=str(v.get('feedback'))[:200])
            more = check.augment(o, G['units'], rec, rust, w)
            if not more: return dict(key=key, error='no extra inputs')
            vecs, exp = more; n = len(vecs)
            c = [check.run_driver(w / 'drv_c', w / 'extra.bin', w / f'c{i}.out', n) for i in range(R)]
            r = [check.run_driver(exe, w / 'extra.bin', w / f'r{i}.out', n, timeout=120) for i in range(R)]
            valid = [i for i in range(n) if exp[i] != '~']
            cw = [i for i in valid if len({x[i] for x in c}) > 1]; rw = [i for i in valid if len({x[i] for x in r}) > 1]
            steady_bad = [i for i in valid if i not in cw and i not in rw and exp[i] != '!trap' and r[0][i] != c[0][i]]
            ex = None
            for i in (rw or cw)[:1]:
                ex = dict(input=i, c=sorted({x[i][:160] for x in c})[:3], rust=sorted({x[i][:160] for x in r})[:3])
            return dict(key=key, inputs=len(valid), c_wavers=len(cw), rust_wavers=len(rw), both=len(set(cw) & set(rw)), steady_and_different=len(steady_bad), example=ex)
        except Exception as e:
            return dict(key=key, error=f'{type(e).__name__}: {e}'[:200])
if __name__ == '__main__':
    os.makedirs(W, exist_ok=True); jobs = [(j['key'], j['rust']) for j in map(json.loads, sys.stdin) if j]
    with mp.get_context('fork').Pool(6) as p: rows = p.map(one, jobs)
    json.dump(rows, open(sys.argv[1], 'w'), indent=1)
    for r in rows: print({k: v for k, v in r.items() if k != 'example'}); print('   ', r.get('example'))
