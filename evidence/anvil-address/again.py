# SPDX-License-Identifier: GPL-2.0-only
"""30 Dec 2026, A-ADDR1: every stored result the 0.6.2/0.6.3 run showed wrong, and the exhausted ones, judged again on their old
Rust with the live checker (0.6.4 has the C a second time at another address). usage: again.py OUT.json JOBS  (repo root)"""
import json, sys, os, tempfile, multiprocessing as mp
from pathlib import Path
sys.dont_write_bytecode = True; sys.path.insert(0, '.')
from anvil import check, census, oracle as O, VERSION
from anvil.store import Store
OUT = Path('out/anvil'); G = {}
real = check.confirm
def spy(exe, vf, exp, got, bad, work, timeout=120, moved=None):
    e, b, back = real(exe, vf, exp, got, bad, work, timeout)                 # without the moved C
    e2, b2, back2 = real(exe, vf, exp, got, bad, work, timeout, moved)       # with it
    G.setdefault('seen', []).append(dict(row=Path(vf).name, differ=len(b), left=len(b2), moved_ok=bool(moved and moved())))
    return e2, b2, back2
def one(job):
    key, rust = job
    if 'units' not in G:
        G.update(units=O.Units(OUT / 'corpus/lab', OUT / 'objcache'), store=Store(OUT / 'state'), fns={f['key']: f for f in census.load(OUT / 'corpus/lab')})
        check.confirm = spy; check.keep = lambda *a, **k: None               # the trial leaves no kept inputs behind
    G['seen'] = []
    with tempfile.TemporaryDirectory(dir=os.environ['ANVIL_SCRATCH']) as T:
        w = Path(T) / 'w'; w.mkdir()
        try:
            v = check.check(G['store'].get_json(G['store'].item(key)['data']['oracle']), G['units'], G['fns'][key], G['store'].get(rust).decode(), w)
        except Exception as e:
            return dict(key=key, rust=rust, outcome='no verdict', why=f'{type(e).__name__}: {e}'[:300])
    s = v.get('stats') or {}
    return dict(key=key, rust=rust, outcome='refused' if v['verdict'] != 'pass' else 'accepted' if s.get('strong') else 'weak', stage=v['stage'],
                why=(v.get('feedback') or '')[:300], asked=G['seen'], unstable=s.get('unstable'))
if __name__ == '__main__':
    store = Store(OUT / 'state')
    jobs = [(r['key'], r['rust']) for r in map(json.loads, open(OUT / 'state/shown-wrong.jsonl')) if r['at'] > 1798543190]
    jobs += [(i['key'], i['data']['cand']) for i in store.select(state='exhausted', limit=99)]
    with mp.get_context('fork').Pool(int(sys.argv[2])) as p: rows = p.map(one, jobs, chunksize=1)
    json.dump(dict(version=VERSION, rows=rows), open(sys.argv[1], 'w'), indent=1)
    for r in rows: print(r['outcome'], r.get('stage'), r['key'], r.get('asked'), (r['why'] if r['outcome'] == 'no verdict' else '')[:150])
