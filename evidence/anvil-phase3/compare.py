# Compare the state before phase 3 (backup) with now. Read-only.
import sqlite3, json, collections
from pathlib import Path
from compression import zstd
o = lambda p: {k: (s, r, json.loads(d)) for k, s, r, d in sqlite3.connect(f'file:{p}?mode=ro', uri=True).execute('select key,state,reason,data from items')}
a, b = o('out/anvil/phase3-before-recheck/anvil.sqlite.before'), o('out/anvil/state/anvil.sqlite')
C = collections.Counter
print('moves'); [print(f'  {n:6} {x} -> {y}') for (x, y), n in C((a[k][0], b[k][0]) for k in b if k in a).most_common()]
bad = [k for k in b if a[k][0] in ('verified', 'weak') and b[k][0] not in ('verified', 'weak')]
print('left verified/weak:'); [print('  ', b[k][0], k, '|', (b[k][1] or b[k][2].get('feedback', ''))[:150].replace('\n', ' ')) for k in bad]
print('parked:'); [print('  ', k, v[1][:120]) for k, v in b.items() if v[0] == 'parked']
r = [v[2]['result'] for v in b.values() if 'result' in v[2]]
print('results', len(r), 'unstable inputs in', sum(x.get('unstable', 0) > 0 for x in r), 'functions; no countable damaged copy:', sum(x.get('mutants') == 0 for x in r))
print('one distinct output:', C(v[0] for v in b.values() if v[2].get('stats', {}).get('distinct_outputs') == 1))
blob = lambda h: json.loads(zstd.decompress((Path('out/anvil/state/cas') / h[:2] / (h + '.zst')).read_bytes()))
inp, small = C(), 0
for v in b.values():
    if v[0] in ('verified', 'weak'):
        c = blob(v[2]['oracle'])['contract']; inp[c.get('inputs', 1)] += 1; small += c['variant'].endswith('+small') if 'variant' in c else 0
print('inputs version', dict(inp), 'index-sized integers', small)
