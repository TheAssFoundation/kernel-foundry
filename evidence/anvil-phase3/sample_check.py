#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run this checkout's checker on a random sample of stored results. Read-only; no model.
    python3 -B evidence/anvil-phase3/sample_check.py STATE N SEED OUT.json [MATCH]"""
import json, os, random, re, sqlite3, sys, tempfile, collections
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from compression import zstd
sys.path.insert(0, os.getcwd())
from anvil import census, check, oracle as oracles
state, n, seed, dest = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
match = sys.argv[5] if len(sys.argv) > 5 else ''
S = Path('out/anvil/state'); C = Path('out/anvil/corpus/lab')
blob = lambda h: zstd.decompress((S / 'cas' / h[:2] / (h + '.zst')).read_bytes())
db = sqlite3.connect(f'file:{S}/anvil.sqlite?mode=ro', uri=True)
rows = [(k, json.loads(d)) for k, d in db.execute('SELECT key,data FROM items WHERE state=? ORDER BY key', (state,)) if re.search(match, k)]
rows = random.Random(seed).sample(rows, min(n, len(rows)))
recs = {f['key']: f for f in census.load(C)}
T = tempfile.TemporaryDirectory(prefix='anvil-sample-', dir='/tmp/opencode'); units = oracles.Units(C, Path(T.name) / 'obj')
def one(a):
    i, (k, d) = a; src = blob(d['result']['rust']).decode(); w = Path(T.name) / str(i)
    try:
        v = check.check(json.loads(blob(d['oracle'])), units, recs[k], src, w)
    except Exception as e:
        return dict(key=k, error=f'{type(e).__name__}: {e}'[:300])
    finally:
        import shutil; shutil.rmtree(w, ignore_errors=True)
    r = d['result']; s = v.get('stats') or {}
    return dict(key=k, passed=v.passed, stage=v['stage'], feedback=v['feedback'][:400], was=[r['killed'], r['mutants']], now=[s.get('killed'), s.get('mutants')],
                strong=s.get('strong'), equivalent=s.get('equivalent'), extra=s.get('extra'), lines=r['lines'], asm='asm!' in src)
with ThreadPoolExecutor(8) as ex: out = list(ex.map(one, enumerate(rows)))
json.dump(out, open(dest, 'w'), indent=1)
c = collections.Counter('error' if 'error' in o else 'FAILS NOW' if not o['passed'] else 'strong' if o['strong'] else 'weak: no copy differs' if o['now'][1] == 0 else 'weak: copies survive' for o in out)
print(state, len(out), dict(c)); print('still weak with asm!:', sum(o.get('asm', False) and o.get('strong') is False for o in out))
for o in out:
    if 'error' in o or not o['passed']: print(o)
