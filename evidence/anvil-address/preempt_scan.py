# SPDX-License-Identifier: GPL-2.0-only
"""30 Dec 2026, A-PRE1: which stored translations lower the preempt counter without the reschedule check, although the compiled C has
the call? Text scan of the Rust, symbol of the C's own object code. Reads only.  usage: preempt_scan.py OUT.json (repo root)"""
import json, sys, re, subprocess, collections
from pathlib import Path
sys.dont_write_bytecode = True; sys.path.insert(0, '.')
from anvil.store import Store
from anvil import census
OUT = Path('out/anvil'); s = Store(OUT / 'state'); fns = {f['key']: f for f in census.load(OUT / 'corpus/lab')}
DOWN = re.compile(r'wrapping_sub\(1\)|\(-1\)|wrapping_neg\(\)|\bdec\b|sub\(1\)|-= ?1|0xffff_?ffff', re.I)
rows = []
for st in ('verified', 'weak'):
    for it in s.select(state=st, limit=10 ** 9):
        src = s.get(it['data']['result']['rust']).decode()
        code = re.sub(r'//[^\n]*|/\*.*?\*/', '', src, flags=re.S)
        if '__preempt_count' not in code or not DOWN.search(code): continue
        rows.append(dict(key=it['key'], state=st, check='preempt_schedule' in code, model=it['data']['result'].get('model'), oracle=it['data']['oracle']))
for r in rows:
    if not r['check']:
        o = s.get_json(r['oracle']); w = o['contract'].get('world')
        r['c_calls_it'] = 'preempt_schedule' in json.dumps(w or {}) or 'preempt_schedule' in ' '.join(o.get('shims', []) + o.get('traps', []))
json.dump(rows, open(sys.argv[1], 'w'), indent=1)
print(collections.Counter((r['state'], 'has the check' if r['check'] else 'no check, C calls preempt_schedule' if r['c_calls_it'] else 'no check, C does not either') for r in rows))
print([r['key'] for r in rows if not r['check'] and r['c_calls_it'] and r['state'] == 'verified'][:12])
