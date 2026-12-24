#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""How many functions set aside for "no input contract" get one now? Read-only, no model. sample_unsupported.py N SEED"""
import collections, os, random, shutil, sqlite3, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, os.getcwd())
from anvil import census, layout, oracle as O
C = Path('out/anvil/corpus/lab'); db = sqlite3.connect('file:out/anvil/state/anvil.sqlite?mode=ro', uri=True)
ks = [k for k, in db.execute("select key from items where state='unsupported' and reason like 'no input contract%' order by key")]
ks = random.Random(int(sys.argv[2])).sample(ks, int(sys.argv[1])); recs = {f['key']: f for f in census.load(C)}
T = tempfile.TemporaryDirectory(prefix='anvil-uns-', dir='/tmp/opencode'); u = O.Units(C, Path(T.name) / 'o')
def one(a):
    i, k = a; r = recs[k]; row = u.rows[r['tu']]; w = Path(T.name) / str(i)
    try:
        text = census.load_i(C, row['i'])[r['start']:r['stop']].decode('utf8', 'replace')
        o = O.build(r, u, w, text, layouts=layout.params(C, row, r) if layout.needed(r) else None)
        return k, 'supported now: ' + ('small' if 'small' in o['contract']['variant'] else 'other'), o['stats']
    except Exception as e:
        return k, type(e).__name__ + ' ' + str(e)[:40], None
    finally:
        shutil.rmtree(w, ignore_errors=True)
with ThreadPoolExecutor(8) as ex: out = list(ex.map(one, enumerate(ks)))
print(len(ks), collections.Counter(x[1].split(' (')[0] for x in out).most_common(8))
for x in out:
    if x[2]: print(x)
