# SPDX-License-Identifier: GPL-2.0-only
"""28 Dec 2026, step 6.4: stored results judged again by the ordinary checker (8 damaged copies), read only, in a
folder of its own. usage: rejudge.py OUT.json KEY... | --sample N [--state verified]   (from the repo root)"""
import json, sqlite3, sys, os, tempfile, time, random, collections as C, multiprocessing as mp
from pathlib import Path
from compression import zstd
sys.dont_write_bytecode = True; sys.path.insert(0, '.')
from anvil import oracle as O, check, census, pool
S = Path('out/anvil/state'); L = Path('out/anvil/corpus/lab'); W = '/tmp/opencode/in1'
raw = lambda h: zstd.decompress((S / 'cas' / h[:2] / (h + '.zst')).read_bytes())
F = None
def one(k):
    global F
    F = F or {f['key']: f for f in census.load(L)}
    db = sqlite3.connect(f'file:{S}/anvil.sqlite?mode=ro', uri=True)
    s, d = db.execute('select state,data from items where key=?', (k,)).fetchone(); d = json.loads(d); t = time.time()
    with tempfile.TemporaryDirectory(dir=W) as T:
        os.environ['ANVIL_SCRATCH'] = T; w = Path(T) / 'a'; w.mkdir(); q = Path(T) / 'b'; q.mkdir()
        try:
            U = O.Units(L, W + '/objs'); o = pool.make_oracle(U, F[k], w, k)
            v = check.check(o, U, F[k], raw(d['result']['rust']).decode(), q, mutants=8)
            st = v.get('stats') or {}
            return dict(key=k, was=s, verdict=v['verdict'], stage=v.get('stage'), strong=st.get('strong'), killed=st.get('killed'), extra=st.get('extra'), shaped=st.get('shaped'),
                        was_extra=d['result'].get('extra'), secs=round(time.time() - t, 1), feedback=(v.get('feedback') or '')[:300])
        except Exception as e:
            return dict(key=k, was=s, verdict='error', stage=type(e).__name__, feedback=str(e)[:300], secs=round(time.time() - t, 1))
if __name__ == '__main__':
    out, a = sys.argv[1], sys.argv[2:]
    if a[0] == '--sample':
        st = a[a.index('--state') + 1] if '--state' in a else 'verified'
        db = sqlite3.connect(f'file:{S}/anvil.sqlite?mode=ro', uri=True)
        ks = sorted(r[0] for r in db.execute('select key from items where state=?', (st,))); random.Random(1228).shuffle(ks); ks = ks[:int(a[1])]
    else:
        ks = a
    os.makedirs(W + '/objs', exist_ok=True); r = []
    with mp.get_context('fork').Pool(4, maxtasksperchild=20) as p:
        for x in p.imap_unordered(one, ks):
            r.append(x); json.dump(r, open(out, 'w'), indent=0)
    print(len(r), C.Counter((x['was'], x['verdict'], x.get('stage'), x.get('strong')) for x in r))
    for x in r:
        if x['verdict'] != 'pass' or not x.get('strong'): print(x['key'], x['verdict'], x.get('stage'), x.get('strong'), x['feedback'][:160].replace('\n', ' '))
    print('seconds per result: median', sorted(x['secs'] for x in r)[len(r) // 2], 'max', max(x['secs'] for x in r))
