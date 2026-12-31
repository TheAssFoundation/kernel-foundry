#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""A-JUDGE1 (owner, 31 Dec 2026: "do just normal lets ease it in and see if anything changes from doing that"): the
in-kernel judge as it stands (walk.py: the log as the judge), on a small seeded sample of stored WEAK results that the
booted lab kernel really calls. A report: it writes nothing to the store, and a pass stays weak.
    step 1, on the desktop (reads the store):  ease_in.py export OUT_DIR N SEED System.map
    step 2, in the sandbox (ram_scope vm, private_net): walk.py ... --src OUT_DIR --names OUT_DIR/names.txt
    step 3: ease_in.py count OUT.json
Written with AI assistance (Claude)."""
import json, os, random, sys, collections
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[1]
RUSTC = ['rustc', '--edition', '2021', '--crate-type', 'staticlib', '--crate-name', 'cand', '-C', 'panic=abort', '-C', 'opt-level=2', '-C', 'overflow-checks=on',
         '-C', 'debug-assertions=off', '-C', 'codegen-units=1', '--cap-lints', 'allow']


def unused(corpus, units, rec):
    """The places (0, 1, ...) of the parameters the function's own text never names. walk.py needs them: when the built
    function reads fewer argument registers than the text has parameters, it may only be asked if the ones left out are
    these and they are the last (then no argument has moved)."""
    import re
    from anvil import census
    text = census.load_i(corpus, units.rows[rec['tu']]['i'])[rec['start']:rec['stop']].decode('utf8', 'replace')
    body = text[text.find('{'):]
    return [k for k, p in enumerate(rec.get('params') or []) if not p.get('name') or not re.search(r'\b' + re.escape(p['name']) + r'\b', body)]


def export(out, n, seed, smap):
    sys.path.insert(0, str(ROOT))
    from anvil.store import Store
    from anvil import real
    store = Store(ROOT / 'out/anvil/state'); out = Path(out); out.mkdir(parents=True, exist_ok=True)
    syms = collections.Counter(l.split()[2] for l in Path(smap).read_text().splitlines() if len(l.split()) == 3 and l.split()[1] in 'tT')
    weak = sorted(store.select(state='weak', limit=10 ** 9), key=lambda it: it['key'])
    names = collections.Counter(it['key'].split('::')[1] for it in weak)
    have = [it for it in weak if syms.get(it['key'].split('::')[1]) == 1 and names[it['key'].split('::')[1]] == 1 and (it['data'].get('result') or {}).get('rust') and real.load(ROOT / 'out/anvil', it['key'])]
    from anvil import census, oracle
    from anvil.pipeline import load_config
    corpus = ROOT / 'out/anvil/corpus' / load_config(ROOT / 'out/anvil')['corpus']; units = oracle.Units(corpus, ROOT / 'out/anvil/objcache')
    recs = {f['key']: f for f in census.load(corpus)}
    print(f'{len(weak)} weak results; {len(have)} of them have one symbol in the kernel, a stored translation and a recorded real call')
    fns = []
    for it in random.Random(seed).sample(have, min(n, len(have))):
        name = it['key'].split('::')[1]; ref = it['data']['result']['rust']
        (out / f'{name}.rs').write_text(store.get(ref).decode() if len(ref) == 64 else ref)
        fns.append(dict(name=name, key=it['key'], state='weak', reason=(it.get('reason') or '')[:200]))
    (out / 'meta.json').write_text(json.dumps(dict(rustc=RUSTC, functions=fns), indent=1))
    (out / 'unused.json').write_text(json.dumps({f['name']: unused(corpus, units, recs[f['key']]) for f in fns if f['key'] in recs}))
    (out / 'names.txt').write_text('\n'.join(f['name'] for f in fns) + '\n')
    print(len(fns), 'translations written to', out)


if __name__ == '__main__':
    if sys.argv[1] == 'export':
        export(sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5])
    if sys.argv[1] == 'count':
        import re
        rows = json.load(open(sys.argv[2])); c = collections.Counter(); why = collections.Counter(); diff = []
        for r in rows:
            f = (r.get('files') or {}).get('rust') or {}
            if r.get('outcome') != 'ok' and not f.get('states'):
                c['the C could not be asked'] += 1; why['C: ' + re.sub(r' at real call \d+', '', r.get('outcome', '?'))[:70]] += 1
            elif (f.get('not_built') or '').startswith('not asked'):
                c['not asked: the compiler may have dropped an argument of the C'] += 1
            elif f.get('not_built'):
                c['the Rust was not built for the kernel'] += 1
                m = re.search(r'undefined reference to `([^\']+)', f['not_built'])
                why['Rust: ' + ('needs a symbol the kernel does not have by that name' if m else f['not_built'][:60])] += 1
            elif not f.get('states'):
                c['no state to judge on'] += 1
            elif f.get('told'):
                c['DIFFERS from the C'] += 1; diff.append((r['name'], f['told'], f['states'], f.get('by'), str(f.get('first'))[:200]))
            else:
                c['agrees on the paths that ran'] += 1
        print(len(rows), 'weak results asked in the booted kernel')
        for k, n in c.most_common():
            print(f'  {n:3}  {k}')
        for k, n in why.most_common(8):
            print(f'       {n:3}  {k}')
        alone = [(r['name'], f['memory_differs_log_agrees']) for r in rows for f in [(r.get('files') or {}).get('rust') or {}] if f.get('memory_differs_log_agrees')]
        if alone:
            print('  memory differed afterwards while every store and call of the function agreed (counted apart, not held against it):', alone)
        for d in diff:
            print('  differs:', d[0], f'on {d[1]} of {d[2]} states', d[3], '|', d[4])
