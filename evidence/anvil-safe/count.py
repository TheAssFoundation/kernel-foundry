#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""First count for the safe pass (phase 7): how much of the verified Rust is unsafe, and why.

Reads the stored translations of every verified function; changes nothing. A rough count by pattern, not a parse:
good for sizes and for choosing where to start, not for a claim about one function. Usage: count.py OUT.json"""
import collections, json, re, sqlite3, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from anvil.store import Store

BLOCK = re.compile(r'\bunsafe\s*\{'); UFN = re.compile(r'\bunsafe\s+(?:extern\s+"C"\s+)?fn\b'); RAW = re.compile(r'\*(?:const|mut)\s')
ENTRY = re.compile(r'pub\s+(?:unsafe\s+)?extern\s+"C"\s+fn\s+\w+\s*\(([^)]*)\)', re.S)
DEREF = re.compile(r'\(\*\w|\*\w+\.(?:add|offset|sub)\(|\.read(?:_volatile|_unaligned)?\(|\.write(?:_volatile|_unaligned)?\(|\*\(\w')
WHY = ('hardware', 'pointer from C', 'shared state', 'calls kernel C', 'not needed')


def why(code):
    """Every reason that applies; 'not needed' only when none of the others does."""
    m = ENTRY.search(code)
    out = []
    if 'asm!' in code:
        out.append('hardware')
    if m and RAW.search(m.group(1)):
        out.append('pointer from C')
    if re.search(r'static\s+mut\b|addr_of(?:_mut)?!', code):
        out.append('shared state')
    if re.search(r'extern\s+"C"\s*\{', code):
        out.append('calls kernel C')
    return out or ['not needed']


def main():
    st = Store(ROOT / 'out/anvil/state')
    c = sqlite3.connect(f"file:{ROOT}/out/anvil/state/anvil.sqlite?mode=ro", uri=True)
    t = collections.Counter(); reasons = collections.Counter(); only = collections.Counter(); lines = collections.Counter(); ex = collections.defaultdict(list)
    for key, d in c.execute("select key,data from items where state='verified' order by key"):
        h = (json.loads(d).get('result') or {}).get('rust')
        if not h:
            continue
        code = re.sub(r'//[^\n]*', '', st.get(h).decode('utf8', 'replace'))
        m = ENTRY.search(code); n = code.count('\n') + 1
        w = why(code)
        t['functions'] += 1; t['lines'] += n
        t['declared unsafe as a whole (unsafe fn)'] += bool(UFN.search(code))
        t['unsafe blocks'] += len(BLOCK.findall(code))
        t['raw pointer parameters'] += len(RAW.findall(m.group(1))) if m else 0
        t['functions with a raw pointer parameter'] += bool(m and RAW.search(m.group(1)))
        t['raw dereferences'] += len(DEREF.findall(code))
        for r in w:
            reasons[r] += 1
        k = w[0] if len(w) == 1 else 'several reasons'
        only[k] += 1; lines[k] += n
        if len(ex[k]) < 8:
            ex[k].append(key)
    out = dict(totals=dict(t), reason_applies=dict(reasons), functions_by_single_reason=dict(only), lines_by_single_reason=dict(lines), examples=dict(ex))
    Path(sys.argv[1]).write_text(json.dumps(out, indent=1, sort_keys=True))
    print(json.dumps({k: v for k, v in out.items() if k != 'examples'}, indent=1, sort_keys=True))


if __name__ == '__main__':
    main()
