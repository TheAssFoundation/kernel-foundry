# SPDX-License-Identifier: GPL-2.0-only
"""One frozen control, judged N times by the code of the current folder: is a changed outcome the code or the run?
    python3 -B /path/evidence/anvil-piles/one_control.py KEY-PART N       Stores nothing. Written with AI assistance (Claude)."""
import sys, os, json, tempfile
from pathlib import Path
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'
from anvil import controls, VERSION
from anvil.store import Store
from anvil.pipeline import load_config
OUT = Path('out/anvil'); corpus = OUT / 'corpus' / load_config(OUT)['corpus']
js = [j for j in controls.jobs(Store(OUT / 'state')) if sys.argv[1] in j[1]]
with tempfile.TemporaryDirectory(dir='/tmp') as T:
    controls._init((str(OUT), str(corpus), T))
    for j in js:
        for n in range(int(sys.argv[2])):
            r = controls._one(j); print(VERSION, r['label'], r['key'].split('::')[1], r['outcome'], r.get('stage'), (r.get('why') or '')[:140], r.get('secs'), flush=True)
