# SPDX-License-Identifier: GPL-2.0-only
"""A translation against the test the walker's inputs gave: Anvil's unchanged `check.check`.
    WALK_KEY=... WALK_CORPUS=... WALK_OBJ=... WALK_OUT=... python3 -B judge.py TRANSLATION.rs [oracle.json]
Written with AI assistance (Claude)."""
from base import *
src = Path(sys.argv[1]).read_text(); o = json.load(open(sys.argv[2] if len(sys.argv) > 2 else W / 'oracle.json'))
w = Path(tempfile.mkdtemp(dir=W, prefix='judge.')); t = time.time()
r = check.check(o, U, rec, src, w)
print('verdict:', {k: (v if not isinstance(v, str) else v[:600]) for k, v in r.items() if k not in ('seen',)} if isinstance(r, dict) else r)
print(round(time.time() - t), 's')
