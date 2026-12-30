#!/usr/bin/env python3
"""A-REAL2: plans for recording the functions that already have a stored result (verified, weak, or waiting for a check),
from the contract their oracle was made with. Reads the store; run on the desktop while a run writes it.
    python3 -B evidence/anvil-real/stored.py BOOT.json PLANS.json      (BOOT.json: record.py's list of called functions)
Written with AI assistance (Claude)."""
import collections, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from anvil import census, real
from anvil.pipeline import load_config
from anvil.store import Store
OUT = ROOT / 'out/anvil'
cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
fns = {f['key']: f for f in census.load(corpus)}
names = collections.Counter(k.split('::')[1] for k in fns)
called = set(json.loads(Path(sys.argv[1]).read_text())['called'])
store = Store(OUT / 'state')
plans, why = [], collections.Counter()
for state in ('verified', 'weak', 'check'):
    for it in store.select(state=state):
        key = it['key']; name = key.split('::')[1]
        if name not in called or names[name] != 1 or key not in fns:
            continue
        ref = it['data'].get('oracle')
        c = store.get_json(ref)['contract'] if ref else None
        if not c or not c.get('world') or c.get('real'):
            why['no objects behind its pointers (nothing to record but integers)' if c else 'no oracle'] += 1; continue
        p = real.plan(c, fns[key])
        if isinstance(p, str):
            why[p.split(':')[0]] += 1; continue
        plans.append(dict(p, key=key, state=state))
Path(sys.argv[2]).write_text(json.dumps(plans))
print(len(plans), 'plans;', dict(collections.Counter(p['state'] for p in plans)), '; left out:', dict(why))
