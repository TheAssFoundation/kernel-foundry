#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Print the prompt for one function, no model. prompt.py KEY"""
import os, sys, tempfile
sys.path.insert(0, os.getcwd())
from pathlib import Path
from anvil import census, context, pipeline, store, translate, pool
with tempfile.TemporaryDirectory() as t:
    os.environ['ANVIL_SCRATCH'] = t
    U = __import__('anvil.oracle', fromlist=['x']).Units('out/anvil/corpus/lab', t + '/oc')
    rec = {f['key']: f for f in census.load(U.corpus)}[sys.argv[1]]
    o = pool.make_oracle(U, rec, Path(t) / 'w', rec['key']); print(o['contract']['variant'], o['stats'], file=sys.stderr)
    o['callable'] = sorted(n for n in {*rec['calls'], *(o['live'] or [])} if n != rec['name'] and any(u in o['units'] for u in U.symbols.get(n, [])))
    ctx = context.gather(U.corpus, U.rows[rec['tu']], rec)
    print(translate.build_prompt(rec, o, ctx, context.original(U.corpus, rec)))
