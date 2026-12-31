"""A-SM5: what Smatch saw callers pass, as changes the in-kernel judge can make at a real call (evidence/anvil-vm/enter.py
--smatch): {function: [[parameter index, None | offset in the object it points at, bytes, [values]]]}. Offsets come from
Anvil's own layout of the function's contract; fields behind a second pointer are left out.
    python3 -B evidence/anvil-smatch/vm_hints.py NAMES.txt OUT.json
Written with AI assistance (Claude)."""
import sys, os, json, tempfile
from pathlib import Path
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'; os.environ['ANVIL_KLEE'] = '0'
from anvil import oracle as O, census, context, smatch
from anvil.pipeline import load_config
OUT = Path('out/anvil'); corpus = OUT / 'corpus' / load_config(OUT)['corpus']
units = O.Units(corpus, OUT / 'objcache'); rows = smatch.load(corpus)
fns = {}
for f in census.load(corpus):
    fns.setdefault(f['name'], []).append(f)
names = Path(sys.argv[1]).read_text().split(); out = {}; real = smatch.hints
for name in names:
    for rec in fns.get(name, []):
        got = []

        def hints(c, rec, row, got=got):
            h = real(c, rec, row)
            if not got:
                got.append((c, h))
            return h
        smatch.hints = hints
        try:
            with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
                O.build_world(rec, units, Path(T), context.original(corpus, rec) or '', key=rec['key'])
        except O.Unsupported:
            pass
        if not got:
            continue
        c, h = got[0]; index = {p['name']: i for i, p in enumerate(rec['params'])}; nodes = {n['name']: n for n in c['world']['nodes']}
        mine = {p['node']: p['name'] for p in c['params'] if p['role'] == 'node'}; ids = {n['id']: n for n in c['world']['nodes']}
        for k in h:
            vals = sorted({v for lo, hi in k[-1] for v in (lo, hi, (lo + hi) // 2)})[:8] if k[0] != 'ptr' else []
            if k[0] == 'int':
                out.setdefault(name, []).append([index[k[1]], None, 8, vals])
            elif k[0] == 'hot':
                n = nodes[k[1]]; par = mine.get(n['id'])
                f = next(x for x in n['hot'] if x.get('path') == k[2] and x['kind'] == 'int')
                if par is not None:
                    out.setdefault(name, []).append([index[par], f['off'], f['bits'] // 8, vals])
    print(name, len(rows.get(fns[name][0]['key'], {}).get('in', [])) if name in fns else '-', out.get(name, []), flush=True)
Path(sys.argv[2]).write_text(json.dumps(out, indent=1))
print(len(names), 'functions;', len(out), 'with a value the judge can set;', sum(len(v) for v in out.values()), 'arguments and fields')
