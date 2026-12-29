# SPDX-License-Identifier: GPL-2.0-only
"""29 Dec 2026, A-CHK2: what catches the planted defects the checker accepts? Each is judged again three ways: as it is,
with four times the extra inputs, with the fuzzer always on. usage: more_look.py RESULT.json OUT.json  (repo root)"""
import json, sys, os, tempfile, time, multiprocessing as mp, collections as C
from pathlib import Path
sys.dont_write_bytecode = True; sys.path.insert(0, '.')
from anvil import check, controls, census, oracle as O
from anvil.store import Store
OUT = Path('out/anvil'); W = '/tmp/opencode/more'; G = {}
WAYS = dict(as_it_is={}, four_times_the_inputs=dict(more_inputs=16000), fuzzer_always=dict(fuzz_always=True)) if len(sys.argv) < 4 else dict(fuzzer_run_1=dict(fuzz_always=True), fuzzer_run_2=dict(fuzz_always=True))
def one(job):
    (label, key, kind, rust, base), way = job
    if not G:
        G.update(units=O.Units(OUT / 'corpus/lab', OUT / 'objcache'), store=Store(OUT / 'state'), fns={f['key']: f for f in census.load(OUT / 'corpus/lab')})
    rec = G['fns'][key]; o = G['store'].get_json(G['store'].item(key)['data']['oracle']); t = time.time()
    with tempfile.TemporaryDirectory(dir=W) as T:
        os.environ['ANVIL_SCRATCH'] = T; w = Path(T) / 'w'; w.mkdir()
        try:
            v = check.check(o, G['units'], rec, rust, w, mutants=8, **WAYS[way]); st = v.get('stats') or {}
            out = 'refused' if v['verdict'] != 'pass' else 'accepted' if st.get('strong') else 'weak'
            return dict(label=label, key=key, kind=kind, way=way, outcome=out, secs=round(time.time() - t, 1), extra=st.get('extra'), fuzzed=st.get('fuzzed'))
        except Exception as e:
            return dict(label=label, key=key, kind=kind, way=way, outcome='error', why=f'{type(e).__name__}: {e}'[:120], secs=round(time.time() - t, 1))
if __name__ == '__main__':
    os.makedirs(W, exist_ok=True)
    want = {(r['label'], r['key']) for r in json.load(open(sys.argv[1]))['rows'] if r['label'].startswith('plant') and r['outcome'] in ('accepted', 'weak')}
    jobs = [(j, w) for j in controls.jobs(Store(OUT / 'state'), planted=300) if (j[0], j[1]) in want for w in WAYS]
    with mp.get_context('fork').Pool(8, maxtasksperchild=10) as p: rows = p.map(one, jobs)
    json.dump(rows, open(sys.argv[2], 'w'), indent=1)
    for w in WAYS:
        r = [x for x in rows if x['way'] == w]; print(f"{w:24}", dict(C.Counter(x['outcome'] for x in r)), 'median seconds', sorted(x['secs'] for x in r)[len(r) // 2], 'sum', round(sum(x['secs'] for x in r)))
    by = {}
    for x in rows: by.setdefault((x['label'], x['key'], x['kind']), {})[x['way']] = x['outcome']
    for k, v in by.items():
        if len(set(v.values())) > 1: print(k, v)
