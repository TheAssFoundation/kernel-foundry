# SPDX-License-Identifier: GPL-2.0-only
"""After the fixes of 26 December (a word of 0 is not a word of 1; long answers folded): what became of every stored result
that was judged again. Reads the state before (out/anvil/weak-before) and the live state, both read only. Run from the
repository root:  python3 -B evidence/anvil-weak/aw3_compare.py [--list]"""
import collections as C, json, sqlite3, sys

before = sqlite3.connect('file:out/anvil/weak-before/anvil.sqlite?mode=ro', uri=True)
now = sqlite3.connect('file:out/anvil/state/anvil.sqlite?mode=ro', uri=True)
was = {k: (s, json.loads(d)) for k, s, d in before.execute("SELECT key,state,data FROM items WHERE state IN ('verified','weak')")}
moves, waiting, refused, better, worse, same = C.Counter(), 0, [], 0, 0, 0
for k, s1, r1, d1 in now.execute('SELECT key,state,reason,data FROM items'):
    if k not in was:
        continue
    s0, d0 = was[k]
    if s1 in ('new', 'check'):
        waiting += 1
        continue
    d1 = json.loads(d1)
    a, z = d0['result'], d1.get('result') or {}
    if s1 in ('verified', 'weak') and z.get('at', 0) == a.get('at', 0) and (z.get('killed'), z.get('mutants')) == (a['killed'], a['mutants']) and d1.get('oracle') == d0.get('oracle'):
        continue                                    # not judged again
    moves[(s0, s1)] += 1
    if s1 in ('verified', 'weak'):
        x, y = a['killed'] * max(1, z.get('mutants', 0)), z.get('killed', 0) * max(1, a['mutants'])
        better += y > x; worse += y < x; same += y == x
    else:
        h = (d1.get('history') or [{}])[-1]
        refused.append((s0, s1, h.get('stage', ''), k))
print(f'still waiting to be judged: {waiting}')
print('judged again, state before -> now:')
for (a, b), n in sorted(moves.items(), key=lambda t: -t[1]):
    print(f'  {n:>6}  {a} -> {b}')
print(f'share of damaged copies rejected: higher {better}, the same {same}, lower {worse}')
print(f'stored translations refused (they wait in the translate queue; no model is called for them with --only new,check): {len(refused)}')
by = C.Counter((s0, st) for s0, _, st, _ in refused)
for (s0, st), n in by.most_common():
    print(f'  {n:>6}  was {s0}, failed at: {st or "?"}')
if '--list' in sys.argv:
    for r in sorted(refused):
        print('   ', *r)
