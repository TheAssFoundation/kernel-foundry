#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""A-GEN1: does the compiled C of each A-PRE1 suspect call the scheduler from the function's OWN code (objdump of the
function in its object file), or only from another function of the same file? Reads only.
    python3 -B evidence/anvil-gen/own_call.py REACH.json OUT.json      Written with AI assistance (Claude)."""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from anvil import check, census, oracle as O
from anvil.pipeline import load_config
from anvil.store import Store
OUT = ROOT / 'out/anvil'; cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
units = O.Units(corpus, OUT / 'objcache'); s = Store(OUT / 'state'); fns = {f['key']: f for f in census.load(corpus)}
rows = json.loads(Path(sys.argv[1]).read_text())
for r in rows:
    key = r['key']; rec = fns[key]; o = s.get_json(s.item(key)['data']['oracle'])
    with tempfile.TemporaryDirectory() as T:
        cl = check._closure(o, units, rec, Path(T)); Path(T).mkdir(exist_ok=True)
        obj = units.obj(rec['tu'], 'plain', entries=[rec['name']], work=Path(T), expose=cl.expose)
        d = subprocess.run(['objdump', '-dr', '--no-show-raw-insn', str(obj)], capture_output=True, text=True).stdout
    parts = re.split(r'\n(?=[0-9a-f]+ <[^>]+>:\n)', d)
    own = [p for p in parts if re.match(r'[0-9a-f]+ <(?:\w*?_)?' + re.escape(rec['name']) + r'(?:\.\w+)*>:', p)]
    r['own_parts'] = len(own)
    r['own_calls_scheduler'] = sum(p.count('preempt_schedule') for p in own)
    r['own_lowers_counter'] = sum(len(re.findall(r'\b(?:dec|sub)[lq]?\s[^\n]*\n?[^\n]*__preempt_count|__preempt_count[^\n]*\n[^\n]*\bdec', p)) for p in own)
    print(key, r['own_parts'], r['own_calls_scheduler'], r['zero_tells'], flush=True)
Path(sys.argv[2]).write_text(json.dumps(rows, indent=1))
ok = [r for r in rows if r['own_parts']]
print(dict(suspects=len(rows), found_in_object=len(ok), own_code_calls_scheduler=sum(1 for r in ok if r['own_calls_scheduler']),
           of_those_reached_by_an_input=sum(1 for r in ok if r['own_calls_scheduler'] and (r['zero_tells'] or r['one_tells'])),
           not_in_own_code=sum(1 for r in ok if not r['own_calls_scheduler'])))
