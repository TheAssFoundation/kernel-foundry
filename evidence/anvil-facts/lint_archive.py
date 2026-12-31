#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""The trap checks of anvil/facts.py read over a folder of exported translations (the layout of `anvil export` and of
the release archive: DIR/<source file>/<function>.rs). Nothing is compiled or run; the store is not touched.
    python3 -B evidence/anvil-facts/lint_archive.py DIR OUT.json      (repository root; needs `anvil facts build`)
Written with AI assistance (Claude)."""
import collections, json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from anvil import census, facts

OUT = Path(os.environ.get('ANVIL_OUT', ROOT / 'out/anvil'))
corpus = OUT / 'corpus' / os.environ.get('ANVIL_CORPUS', 'lab')
src, dest = Path(sys.argv[1]), Path(sys.argv[2])
cards = facts.load(corpus)
if not cards:
    sys.exit('no fact cards: anvil/bin/anvil facts build')
fns = {f['key']: f for f in census.load(corpus)}
rows = {}
with open(corpus / 'tu.jsonl') as fh:
    for l in fh:
        r = json.loads(l); rows[r['obj']] = r
texts, out, by, read, missing = {}, [], collections.Counter(), 0, 0
files = sorted(src.rglob('*.rs'), key=lambda p: (fns.get(f"{p.parent.relative_to(src)}::{p.stem}", {}).get('tu', ''), str(p)))
for p in files:
    key = f"{p.parent.relative_to(src)}::{p.stem}"
    rec, card = fns.get(key), cards.get(key)
    if not rec or not card:
        missing += 1
        continue
    row = rows[rec['tu']]
    if row['i'] not in texts:
        texts.clear(); texts[row['i']] = census.load_i(corpus, row['i'])
    pre = texts[row['i']][rec['start']:rec['stop']].decode('utf8', 'replace')
    found = facts.lint(card, p.read_text(errors='replace'), pre)
    read += 1
    if found:
        for code, _ in found:
            by[code] += 1
        out.append(dict(key=key, checks=[c for c, _ in found], said=[m for _, m in found]))
rep = dict(folder=str(src), read=read, not_in_this_census=missing, with_a_finding=len(out), by_check=dict(by.most_common()), rows=out)
dest.write_text(json.dumps(rep, indent=1, sort_keys=True) + '\n')
print(json.dumps({k: v for k, v in rep.items() if k != 'rows'}, indent=1))
