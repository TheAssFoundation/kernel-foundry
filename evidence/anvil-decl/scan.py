"""A-MEM3 (c): does a stored translation declare a C function with a return type WIDER than the C's? Then the Rust
reads bits of the return register the C never set (`amd_pmu_disable_event`: a C `bool` read as i32). Reads the store.
    python3 -B evidence/anvil-decl/scan.py OUT.json
Written with AI assistance (Claude)."""
import sys, os, re, json, collections
from pathlib import Path
sys.path.insert(0, os.getcwd())
from anvil import census
from anvil.pipeline import load_config
from anvil.store import Store
OUT = Path('out/anvil'); cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
store = Store(OUT / 'state')
rets = collections.defaultdict(set)
for f in census.load(corpus):
    r = f.get('ret') or {}
    k = r.get('kind')
    rets[f['name']].add(0 if k == 'void' else 64 if k == 'ptr' else 8 if k == 'bool' or r.get('bool') else r.get('bits', 64) if k == 'int' else -1)
WIDTH = dict(bool=8, i8=8, u8=8, i16=16, u16=16, i32=32, u32=32, i64=64, u64=64, isize=64, usize=64, c_int=32, c_uint=32, c_long=64, c_ulong=64)
DECL = re.compile(r'\bfn\s+(\w+)\s*\(([^()]*(?:\([^()]*\)[^()]*)*)\)\s*(?:->\s*([^;{]+?))?\s*;')
FNPTR = re.compile(r'fn\s*\(([^()]*)\)\s*->\s*(\w+)')


def width(t):
    if t is None:
        return 0
    t = t.strip()
    if t == '!':
        return None
    if t.startswith('*') or t.startswith('Option<') or t.startswith('&'):
        return 64
    return WIDTH.get(t.split('::')[-1])


hits, guessed, seen, decls = [], [], 0, 0
for state in ('verified', 'weak'):
    for it in store.select(state=state, limit=1000000):
        ref = ((it.get('data') or {}).get('result') or {}).get('rust')
        if not ref:
            continue
        src = store.get(ref).decode(); seen += 1
        bare = re.sub(r'//[^\n]*', '', src)
        for block in re.findall(r'extern\s+"C"\s*\{([^}]*)\}', bare):
            for name, args, ret in DECL.findall(block):
                c = rets.get(name)
                if not c or len(c) != 1:
                    continue
                cw = next(iter(c)); rw = width(ret or None); decls += 1
                if cw < 0 or rw is None:
                    continue
                if rw > cw:
                    hits.append(dict(key=it['key'], state=state, callee=name, c_bits=cw, rust=(ret or '()').strip()))
                elif not args.strip() and not ret and cw > 0 and 'transmute' in bare:
                    types = sorted({f'fn({a}) -> {r}' for a, r in FNPTR.findall(bare) if (width(r) or 0) > cw})
                    if types:
                        guessed.append(dict(key=it['key'], state=state, callee=name, c_bits=cw, through=types[:3]))
json.dump(dict(translations=seen, declarations_compared=decls, wider=hits, through_a_pointer=guessed), open(sys.argv[1], 'w'), indent=1)
print('translations read', seen, '| declarations of known C functions compared', decls)
print('declared with a WIDER return type than the C has:', len(hits), 'in', len({h['key'] for h in hits}), 'functions')
print(collections.Counter((h['c_bits'], h['rust']) for h in hits).most_common(12))
print('declared without a signature and called through a pointer type with a wider return:', len(guessed))
for g in guessed[:20]:
    print('  ', g)
