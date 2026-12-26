#!/usr/bin/env python3
"""Is a translation with one planted error accepted? Reads the state read-only, uses this checkout's checker, temp folders only.
    sabotage.py KEY 'old text' 'new text'  [--show N]"""
import json, os, sqlite3, sys, tempfile
from pathlib import Path
sys.path.insert(0, os.getcwd())
from compression import zstd
from anvil import census, check, oracle as oracles
key, old, new = sys.argv[1:4]
out = Path(os.environ.get('ANVIL_OUT', 'out/anvil')); state = out / os.environ.get('ANVIL_STATE', 'state')
db = sqlite3.connect(f'file:{state}/anvil.sqlite?mode=ro', uri=True)
d = json.loads(db.execute('select data from items where key=?', (key,)).fetchone()[0])
blob = lambda h: zstd.decompress((state / 'cas' / h[:2] / (h + '.zst')).read_bytes())
src = blob(d['result']['rust']).decode(); o = json.loads(blob(d['oracle']))
assert src.count(old) == 1, f'{src.count(old)} places hold the old text'
rec = next(f for f in census.load(out / 'corpus/lab') if f['key'] == key)
c = o['contract']
print('contract:', c.get('variant'), '| world:', bool(c.get('world')), '| params:', [(p['name'], p['role']) for p in c['params']])
if c.get('world'):
    w = c['world']
    print('world: nodes', [(n.get('name'), n.get('kind'), n.get('size')) for n in w['nodes']][:12], '| stubs', [s['name'] for s in w['stubs']][:12], '| globals', [g['sym'] for g in w['globals']][:8])
if '--show' in sys.argv:
    n = int(sys.argv[sys.argv.index('--show') + 1])
    for e in [e for e in o['tune_expected'] if e != '~'][:n]:
        print('  expected line:', e[:600])
with tempfile.TemporaryDirectory(prefix='anvil-sab-', dir=os.environ.get('ANVIL_SCRATCH')) as T:
    units = oracles.Units(out / 'corpus/lab', Path(T) / 'obj')
    for label, text in (('stored', src), ('with the planted error', src.replace(old, new))):
        v = check.check(o, units, rec, text, Path(T) / label.split()[0], mutants=0)
        print(f"{label}: {v['verdict']} {v['stage']}  " + (v['feedback'][:700].replace('\n', '\n    ') if not v.passed else json.dumps({k: v['stats'][k] for k in ('tune', 'held', 'shaped', 'strong')})))
