#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""How many functions get a world? No model, nothing stored. sample.py N SEED WHAT [WORKERS]; WHAT = a tier (T3, T4) or
`aside` (set aside in the live store). The full oracle is built for each."""
import collections, json, multiprocessing, os, random, re, shutil, sqlite3, sys, tempfile, time, traceback
from pathlib import Path
sys.path.insert(0, os.getcwd())
from anvil import census, layout, oracle as O
from anvil.engine import Unsupported
C = Path('out/anvil/corpus/lab'); F = {f['key']: f for f in census.load(C)}; U = O.Units(C, os.environ.get('OBJ', '/tmp/oc'))
def one(k):
    r, t = F[k], time.time(); w = tempfile.mkdtemp()
    try:
        row = U.rows[r['tu']]
        text = census.load_i(C, row['i'])[r['start']:r['stop']].decode('utf8', 'replace')
        o = O.build(r, U, w, text, layouts=layout.params(C, row, r) if layout.needed(r) else None)
        s = o['stats']; return k, 'OK ' + ('world' if o['contract'].get('world') else 'alone'), dict(s, variant=o['contract']['variant'], kb=len(json.dumps(o)) // 1024), time.time() - t
    except Unsupported as e: return k, 'no', str(e), time.time() - t
    except Exception as e: return k, 'BUG ' + type(e).__name__, traceback.format_exc()[-700:], time.time() - t
    finally: shutil.rmtree(w, ignore_errors=True)
if __name__ == '__main__':
    n, seed, what = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    if what == 'aside':
        db = sqlite3.connect('file:out/anvil/state/anvil.sqlite?mode=ro&immutable=1', uri=True)
        ks = [k for k, in db.execute("select key from items where state='unsupported' order by key")]
    elif not os.path.exists(what): ks = sorted(k for k, f in F.items() if f['tier'] == what)
    elif os.path.exists(what): ks = json.load(open(what)); n = min(n, len(ks))
    ks = random.Random(seed).sample(ks, n); t = time.time()
    with multiprocessing.get_context('fork').Pool(int((sys.argv + [10])[4])) as p: out = list(p.imap_unordered(one, ks))
    print(f'{what}: {n} of its functions, {time.time() - t:.0f} s,', dict(collections.Counter(o[1] for o in out)), 'median s', sorted(o[3] for o in out)[n // 2])
    print('variants', dict(collections.Counter(o[2]['variant'] for o in out if o[1][0] == 'O')), 'KB each', sorted(o[2]['kb'] for o in out if o[1][0] == 'O')[::max(1, n // 12)])
    norm = lambda s: re.sub(r'\d+%', 'N%', re.sub(r'(needs|name:|link:|parameter|undefined symbol:|calls) .*', r'\1 …', s))[:90]
    for x, c in collections.Counter(norm(o[2]) if o[1] == 'no' else o[1] for o in out if o[1][0] != 'O').most_common(20): print(c, x)
    for o in out:
        if o[1][0] == 'B': print(o[0], o[2])
        elif o[1] == 'no': print('  -', o[0], '|', o[2][:170])
