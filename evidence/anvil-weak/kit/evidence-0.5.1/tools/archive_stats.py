#!/usr/bin/env python3
"""Statistics over the published archive of verified results (one JSON per function). Reads only."""
import json, os, sys, collections
from pathlib import Path
sys.path.insert(0, '/home/claude/anvil-051/kf')
from anvil import census
arch = Path(sys.argv[1])
fns = {f['key']: f for f in census.load(Path(os.environ['ANVIL_OUT']) / 'corpus/lab')}
rows = []
for p in arch.rglob('*.json'):
    d = json.loads(p.read_text())
    f = fns.get(d['key'])
    d['tier'] = f['tier'] if f else '?'
    d['own'] = f['own'] if f else None
    rows.append(d)
print(len(rows), 'results;', sum(1 for r in rows if r['tier'] == '?'), 'not in this census')
C = collections.Counter
def share(rs, cond):
    return f"{sum(1 for r in rs if cond(r)):6} of {len(rs):6} ({100 * sum(1 for r in rs if cond(r)) / max(1, len(rs)):.0f}%)"
for name, sel in (('all', lambda r: True), ('T0-T2', lambda r: r['tier'] in ('T0', 'T1', 'T2')), ('T3', lambda r: r['tier'] == 'T3'), ('T4', lambda r: r['tier'] == 'T4')):
    rs = [r for r in rows if sel(r)]
    if not rs:
        continue
    print(f'\n== {name}: {len(rs)}')
    print('  no damaged copy counted (0 of 0):      ', share(rs, lambda r: r['mutants'] == 0))
    print('  needed the extra boundary inputs:      ', share(rs, lambda r: r.get('extra', 0) > 0))
    print('  needed libFuzzer inputs:               ', share(rs, lambda r: r.get('fuzzed', 0) > 0))
    print('  every counted copy rejected:           ', share(rs, lambda r: r['mutants'] > 0 and r['killed'] == r['mutants']))
    print('  at the limit (60% to under 75%):       ', share(rs, lambda r: r['mutants'] >= 4 and r['killed'] / r['mutants'] < .75))
    print('  copies that were the same program > 0: ', share(rs, lambda r: r.get('equivalent', 0) + r.get('duplicate', 0) > 0))
    print('  the C took back answers (unstable > 0):', share(rs, lambda r: r.get('unstable', 0) > 0))
    print('  one distinct output only:              ', share(rs, lambda r: r['inputs'].get('distinct_outputs', 2) <= 1))
    ln = sorted(r['lines'] for r in rs); print('  lines of Rust: median', ln[len(ln) // 2], ' 90th', ln[len(ln) * 9 // 10], ' max', ln[-1])
    km = C(f"{r['killed']} of {r['mutants']}" for r in rs)
    print('  rejected K of N:', ', '.join(f'{k}: {v}' for k, v in km.most_common(12)))
    print('  served by:', dict(C(r.get('served_by', '') for r in rs).most_common(4)))
    print('  inputs version/attempts_total>1:', share(rs, lambda r: r.get('attempts_total', 1) > 1))
json.dump(rows, open('/home/claude/anvil-051/logs/archive-rows.json', 'w'))
