#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""28 Dec 2026: blobs of 0 bytes left by the power cut of 27 Dec 04:26. Moves them aside (out/anvil/empty-blobs/, nothing
deleted) and sends parked functions whose stored C answers were one of them back to the start: the C is measured again
and the stored translation is judged on it, no model is asked. Run from the repo root."""
import json, os, shutil, sys
from pathlib import Path
sys.path.insert(0, '.')
from anvil.store import Store
out = Path(os.environ.get('ANVIL_OUT', 'out/anvil'))
store = Store(out / 'state')
aside = out / 'empty-blobs'; aside.mkdir(exist_ok=True)
empty = [p for p in (out / 'state/cas').glob('*/*.zst') if p.stat().st_size == 0]
names = {p.name[:-4] for p in empty}
moved = []
for it in store.select(state='parked'):
    d = it['data']
    if d.get('oracle') in names:
        again = {k: v for k, v in d.items() if k not in ('oracle', 'stats', 'parks', 'resume')}
        if store.move(it['key'], 'new', data=dict(again=again), event='rebuild', reason='stored C answers were an empty file', expect='parked'):
            moved.append(it['key'])
for p in empty:
    shutil.move(str(p), aside / p.name)
print(json.dumps(dict(empty_blobs=len(empty), sent_back=moved), indent=1))
