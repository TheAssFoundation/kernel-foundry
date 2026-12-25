#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""A private run with a real translator: trial.py OUTDIR PER_PILE SEED MAX_CALLS [KEY...]. The live store is only read."""
import collections, json, os, random, sqlite3, sys, time
from pathlib import Path
sys.path.insert(0, os.getcwd())
from anvil import census, pipeline, store
out, per, seed, cap = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
live = Path('out/anvil').resolve(); out.mkdir(parents=True, exist_ok=True)
if not (out / 'corpus').exists(): (out / 'corpus').symlink_to(live / 'corpus')
F = {f['key']: f for f in census.load(live / 'corpus/lab')}
if sys.argv[5:]: keys = sys.argv[5:]
else:
    db = sqlite3.connect(f'file:{live}/state/anvil.sqlite?mode=ro', uri=True)
    piles = [[k for k, in db.execute("select key from items where state='unsupported' order by key")], sorted(k for k, f in F.items() if f['tier'] == 'T3'), sorted(k for k, f in F.items() if f['tier'] == 'T4')]
    keys = [k for i, p in enumerate(piles) for k in random.Random(seed + i).sample(p, per)]
cfg = pipeline.load_config(out); cfg.update(workers=8, routes=[dict(provider='claude', model=os.environ.get('MODEL', 'sonnet'), attempts=3)]); cfg['providers']['claude'] = dict(concurrency=3, max_calls=cap)
st = store.Store(out / 'state'); [st.add(k, 'new') for k in keys]
p = pipeline.Pipeline(out, st, cfg); eng = p.engine(); t = time.time()
eng.run(until_idle=True)
print(f'{len(keys)} functions, {sum(p.calls.values())} calls, {time.time() - t:.0f} s', st.counts())
for k in keys:
    it = st.item(k); d = it['data']; r = d.get('result', {})
    print(it['state'], '|', F[k]['tier'], k, '|', 'calls', r.get('calls', d.get('calls', 0)), '|', f"{r.get('killed')}/{r.get('mutants')}" if r else it['reason'][:110], [h['stage'] for h in d.get('history', [])])
