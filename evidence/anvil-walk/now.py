# SPDX-License-Identifier: GPL-2.0-only
from base import *
seen = []
real = oracle._vote
def spy(cands, closure, live, *a, **k):
    for c in cands: seen.append(c)
    return real(cands, closure, live, *a, **k)
oracle._vote = spy
w = Path(tempfile.mkdtemp(dir=W, prefix='walk0.')); t = time.time()
try: o = pool.make_oracle(U, rec, w, KEY); print('ORACLE', o['contract']['variant'], o['stats'])
except Unsupported as e: print('SET ASIDE:', e)
print(round(time.time() - t), 's; contracts tried:', [c['variant'] for c in seen]); print(w)
json.dump(seen, open(W / 'cands.json', 'w'))
