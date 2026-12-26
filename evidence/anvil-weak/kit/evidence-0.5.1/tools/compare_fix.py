#!/usr/bin/env python3
"""The same stored translations under the unfixed checker (out/state) and the fixed one (out-fix/state): what changed."""
import sqlite3, json, collections
def load(p):
    db = sqlite3.connect(f'file:{p}/anvil.sqlite?mode=ro', uri=True)
    return {k: (s, r, json.loads(d)) for k, s, r, d in db.execute('select key,state,reason,data from items')}
a, b = load('/home/claude/anvil-051/out/state'), load('/home/claude/anvil-051/out-fix/state')
done = [k for k in b if b[k][0] in ('verified', 'weak', 'exhausted', 'unsupported', 'parked')]
print(f'{len(done)} of {len(b)} functions with a world judged by the fixed checker')
moves = collections.Counter((a[k][0], b[k][0]) for k in done)
for (x, y), n in sorted(moves.items(), key=lambda t: -t[1]):
    print(f'  {n:4}  {x} -> {y}')
both = [k for k in done if 'result' in a[k][2] and 'result' in b[k][2]]
ka = sum(a[k][2]['result']['killed'] for k in both); ta = sum(a[k][2]['result']['mutants'] for k in both)
kb = sum(b[k][2]['result']['killed'] for k in both); tb = sum(b[k][2]['result']['mutants'] for k in both)
print(f'damaged copies rejected: before {ka} of {ta} ({100 * ka / max(1, ta):.1f}%), after {kb} of {tb} ({100 * kb / max(1, tb):.1f}%); survivors {ta - ka} -> {tb - kb}')
up = [k for k in both if (b[k][2]['result']['mutants'] - b[k][2]['result']['killed']) < (a[k][2]['result']['mutants'] - a[k][2]['result']['killed'])]
down = [k for k in both if (b[k][2]['result']['mutants'] - b[k][2]['result']['killed']) > (a[k][2]['result']['mutants'] - a[k][2]['result']['killed'])]
print(f'functions with fewer survivors: {len(up)} · with more: {len(down)} · the same: {len(both) - len(up) - len(down)}')
print('distinct outputs of the C: more in', sum(b[k][2]['stats']['distinct_outputs'] > a[k][2]['stats']['distinct_outputs'] for k in both), '· fewer in', sum(b[k][2]['stats']['distinct_outputs'] < a[k][2]['stats']['distinct_outputs'] for k in both))
for k in done:
    if a[k][0] != b[k][0]:
        ra, rb = a[k][2].get('result') or {}, b[k][2].get('result') or {}
        print(f"  {a[k][0]} {ra.get('killed')}/{ra.get('mutants')} -> {b[k][0]} {rb.get('killed')}/{rb.get('mutants')}  {k}  {b[k][1][:110]}")
        if b[k][0] == 'exhausted':
            print('      ' + (b[k][2].get('feedback') or '')[:900].replace('\n', '\n      '))
