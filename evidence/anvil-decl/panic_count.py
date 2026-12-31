"""A-PANIC1 (owner, 31 Dec 2026: "Count first"): a report over the store, nothing refused. How many stored translations
contain a panic (`panic!`, `todo!`, `unimplemented!`, `unreachable!`), and in how many of those the C text of the
function has no BUG, panic or trap at all. Reads the store, stores nothing.
    python3 -B evidence/anvil-decl/panic_count.py OUT.json
Written with AI assistance (Claude)."""
import sys, os, json, re, collections
from pathlib import Path
sys.path.insert(0, os.getcwd())
from anvil import census, oracle
from anvil.store import Store
from anvil.pipeline import load_config
OUT = Path('out/anvil')
RUST = re.compile(r'\b(panic|todo|unimplemented|unreachable)!\s*\(')
C = re.compile(r'\bBUG\b|\bBUG_ON\b|\bpanic\s*\(|__builtin_(unreachable|trap)|\bud2\b|\bunreachable\s*\(|\bdo_exit\b|__noreturn|fortify_panic|__stack_chk_fail')
NOTE = re.compile(r'//[^\n]*(outside this|not (available|translat|implement)|unsupported|cannot|can\'t|omitted|left out|stub|todo|need)[^\n]*\n[^\n]*\b(panic|todo|unimplemented)!', re.I)

corpus = OUT / 'corpus' / load_config(OUT)['corpus']; units = oracle.Units(corpus, OUT / 'objcache'); store = Store(OUT / 'state')
recs = {f['key']: f for f in census.load(corpus)}
tus, rows, n = {}, [], collections.Counter()
for it in store.select(limit=10 ** 9):
    d = it.get('data') or {}; ref = (d.get('result') or {}).get('rust') or d.get('cand') or (d.get('again') or {}).get('cand'); rec = recs.get(it['key'])
    if not ref or rec is None:
        continue
    n['stored translations'] += 1
    src = store.get(ref).decode('utf8', 'replace') if len(ref) == 64 else ref
    code = re.sub(r'"(?:[^"\\]|\\.)*"', '""', src)
    kinds = collections.Counter(m.group(1) for m in RUST.finditer(re.sub(r'//[^\n]*', '', code)))
    if not kinds:
        continue
    n['with a panic of some kind'] += 1
    if rec['tu'] not in tus:
        if len(tus) > 40:
            tus.clear()
        tus[rec['tu']] = census.load_i(corpus, units.rows[rec['tu']]['i'])
    ctext = tus[rec['tu']][rec['start']:rec['stop']].decode('utf8', 'replace')
    c_has = bool(C.search(ctext)); noted = bool(NOTE.search(src))
    was = (d.get('result') or {}).get('strength') or it.get('state')
    if not c_has:
        n['... and the C text of the function has no BUG, panic or trap'] += 1
    if noted:
        n['... with a comment beside it that says something was left out'] += 1
    rows.append(dict(key=it['key'], state=it.get('state'), kinds=dict(kinds), c_has_one=c_has, noted=noted))
json.dump(dict(counts=n, rows=rows), open(sys.argv[1], 'w'), indent=1)
for k, v in n.items():
    print(f'{v:6}  {k}')
print('kinds:', dict(sum((collections.Counter(r['kinds']) for r in rows), collections.Counter())))
print('with a comment, first 12:', [r['key'].split('::')[1] for r in rows if r['noted']][:12])
