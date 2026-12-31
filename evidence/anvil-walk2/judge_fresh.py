# SPDX-License-Identifier: GPL-2.0-only
"""A-WFIX1: the example translation of copy_fpstate_to_sigframe against a test made fresh by today's oracle, through the
unchanged checker.  python3 -B evidence/anvil-walk2/judge_fresh.py KEY TRANSLATION.rs      Stores nothing.
Written with AI assistance (Claude)."""
import sys, os, tempfile, time
from pathlib import Path
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'
from anvil import oracle as O, census, context, check
from anvil.pipeline import load_config
OUT = Path('out/anvil'); corpus = OUT / 'corpus' / load_config(OUT)['corpus']; key = sys.argv[1]
rec = next(f for f in census.load(corpus) if f['key'] == key); U = O.Units(corpus, OUT / 'objcache')
with tempfile.TemporaryDirectory(dir='/tmp') as T:
    t = time.time(); o = O.build(rec, U, Path(T) / 'o', context.original(corpus, rec) or '', key=key)
    print('oracle:', o['contract'].get('variant'), {k: v for k, v in o['stats'].items() if k in ('tune_valid', 'held_valid', 'inputs_from')}, round(time.time() - t), 's')
    r = check.check(o, U, rec, Path(sys.argv[2]).read_text(), Path(T) / 'j')
    print('verdict:', {k: (v if not isinstance(v, str) else v[:600]) for k, v in r.items() if k != 'seen'})
