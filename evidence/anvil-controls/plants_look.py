# SPDX-License-Identifier: GPL-2.0-only
"""29 Dec 2026, A-CHK1: is a planted defect the checker accepted a harmless change or a miss? Each one is run against the
C on N fresh inputs of the function's own generator (other seeds than the checker's).
usage: plants_look.py RESULT.json OUT.json [N]     (from the repo root; RESULT.json is `anvil controls --out`)"""
import json, sys, os, tempfile, multiprocessing as mp, collections as C
from pathlib import Path
sys.dont_write_bytecode = True; sys.path.insert(0, '.')
from anvil import check, controls, vectors as vec, census, oracle as O
from anvil.store import Store
OUT = Path('out/anvil'); W = '/tmp/opencode/plants'; N = int(sys.argv[3]) if len(sys.argv) > 3 else 40000
G = {}
def one(job):
    label, key, kind, rust, base = job
    if not G:
        G.update(units=O.Units(OUT / 'corpus/lab', OUT / 'objcache'), store=Store(OUT / 'state'), fns={f['key']: f for f in census.load(OUT / 'corpus/lab')})
    rec = G['fns'][key]; o = G['store'].get_json(G['store'].item(key)['data']['oracle'])
    with tempfile.TemporaryDirectory(dir=W) as T:
        os.environ['ANVIL_SCRATCH'] = T; w = Path(T) / 'w'; w.mkdir()
        try:
            check.prepare(o, G['units'], rec, w)
            exe, v, _ = check.build_candidate(o, G['units'], rec, rust, w, 'plant', role='translation')
            if v: return dict(label=label, key=key, kind=kind, look='error', why=str(v.get('feedback'))[:120])
            seen = set(o['tune']) | set(o['held']); vs = []
            for r in range(8):
                a, _ = vec.make(o['contract'], rust, f'{key}:look{r}', tune=N // 8, held=0)
                vs += [x for x in a if x.hex() not in seen]
            got_c = check._answered(vs, check._closure(o, G['units'], rec, w), w)
            if not got_c: return dict(label=label, key=key, kind=kind, look='error', why='the C could not be asked')
            vecs, exp = got_c
            got = check.run_driver(exe, w / 'extra.bin', w / 'plant.out', len(vecs), timeout=300)
            counted, bad = check.compare(exp, got)
            if bad:      # the C is asked twice more, as the checker does since 0.6.1
                exp = list(exp)
                for again in range(2):
                    now = check.run_driver(w / 'drv_c', w / 'extra.bin', w / f'c{again}.out', len(vecs))
                    for i in bad:
                        if exp[i] not in ('~', '!trap') and now[i] != exp[i]: exp[i] = '~'
                counted, bad = check.compare(exp, got)
            return dict(label=label, key=key, kind=kind, look='missed' if bad else 'no difference found', differ=len(bad), inputs=counted)
        except Exception as e:
            return dict(label=label, key=key, kind=kind, look='error', why=f'{type(e).__name__}: {e}'[:160])
if __name__ == '__main__':
    os.makedirs(W, exist_ok=True)
    want = {(r['label'], r['key']) for r in json.load(open(sys.argv[1]))['rows'] if r['label'].startswith('plant') and r['outcome'] in ('accepted', 'weak')}
    jobs = [j for j in controls.jobs(Store(OUT / 'state'), planted=300) if (j[0], j[1]) in want]
    rows = []
    with mp.get_context('fork').Pool(6, maxtasksperchild=10) as p:
        for r in p.imap_unordered(one, jobs):
            rows.append(r); json.dump(rows, open(sys.argv[2], 'w'), indent=1); print(r, flush=True)
    print(len(rows), C.Counter(r['look'] for r in rows), C.Counter((r['kind'], r['look']) for r in rows))
