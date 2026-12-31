"""A-UNT1: what still differs between two runs of the SAME C on the SAME input, for results that are weak because
"the C is no steady judge". A fresh oracle (today's Anvil), its test program run four more times; for inputs whose
answer changes, which part changes (return value, calls, memory, a crash, the clock running out) and, from two
verbose runs of one such input, the first line that differs. Reads the store, stores nothing.
    python3 -B evidence/anvil-unt/unsteady.py OUT.json [JOBS] [KEY...]
Written with AI assistance (Claude)."""
import sys, os, json, re, tempfile, collections
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'
OUT = Path('out/anvil')
FIELD = re.compile(r'^(.*?) calls=(\S+) mem=(\S+)(.*)$')


def parts(line):
    m = FIELD.match(line)
    return ('line', line) if not m else m.groups()


def one(key):
    from anvil import check, oracle as O, census, context
    from anvil.pipeline import load_config
    from anvil.proc import run
    cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
    units = O.Units(corpus, OUT / 'objcache')
    rec = next(f for f in census.load(corpus) if f['key'] == key)
    row = dict(key=key)
    try:
        with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
            o = O.build(rec, units, Path(T) / 'o', context.original(corpus, rec) or '', key=key)
            ex = o['tune_expected']; n = len(ex)
            row.update(variant=o['contract'].get('variant', ''), inputs=n, count=sum(e != '~' for e in ex), distinct=len({e for e in ex if e != '~'}))
            w = Path(T) / 'w'; w.mkdir()
            check.prepare(o, units, rec, w)
            runs = [O.run_driver(w / 'drv_c', w / 'tune.bin', w / f'r{k}.out', n) for k in range(4)]
            moved = [i for i in range(n) if len({r[i] for r in runs}) > 1]
            counted = [i for i in moved if ex[i] != '~']
            kinds = collections.Counter()
            for i in moved:
                vs = sorted({r[i] for r in runs})
                if any(v.startswith('!') for v in vs):
                    kinds['crash or clock: ' + ' / '.join(sorted({v.split(' calls=')[0] if v.startswith('!') else 'answer' for v in vs}))] += 1
                    continue
                a, b = parts(vs[0]), parts(vs[1])
                if len(a) < 4 or len(b) < 4:
                    kinds['other'] += 1; continue
                kinds['+'.join(nm for nm, x, y in zip(('return', 'calls', 'memory', 'rest'), a, b) if x != y)] += 1
            row.update(moved=len(moved), moved_counted=len(counted), kinds=dict(kinds))
            first = []
            for i in (counted or moved)[:3]:
                acc = [run([w / 'drv_c', w / 'tune.bin', w / 'x', str(i)], timeout=20).out.strip().split('\n') for _ in range(4)]
                for other in acc[1:]:
                    k = next((j for j, (x, y) in enumerate(zip(acc[0], other)) if x != y), None)
                    if k is not None:
                        first.append([acc[0][k].strip()[:240], other[k].strip()[:240]]); break
            row['first'] = first
            from anvil.store import Store
            d = Store(OUT / 'state').item(key)['data'] or {}
            ref = (d.get('result') or {}).get('rust') or d.get('cand')
            src = Store(OUT / 'state').get(ref).decode() if isinstance(ref, str) and len(ref) == 64 else ref
            if src:
                v = check.check(o, units, rec, src, Path(T) / 'v')
                st = v.get('stats', {})
                row.update(verdict=v['verdict'], stage=v.get('stage'), strong=st.get('strong'), unsteady=st.get('unsteady'), took_back=st.get('unstable'), killed=st.get('killed'), mutants=st.get('mutants'), feedback=(v.get('feedback') or '')[:500])
    except Exception as e:
        row['error'] = type(e).__name__ + ': ' + str(e)[:200]
    return row


if __name__ == '__main__':
    out = sys.argv[1]; jobs = int(sys.argv[2]) if len(sys.argv) > 2 else 12; keys = sys.argv[3:]
    if not keys:
        from anvil.store import Store
        keys = [i['key'] for i in Store(OUT / 'state').select(state='weak') if 'steady' in (i.get('reason') or '')]
    print(len(keys), 'functions', flush=True); rows = []
    from concurrent.futures import as_completed
    with ProcessPoolExecutor(jobs) as ex:
        for fu in as_completed([ex.submit(one, k) for k in keys]):
            r = fu.result(); rows.append(r)
            if len(rows) % 10 == 0:
                json.dump(rows, open(out, 'w'), indent=1)
            print(r['key'].split('::')[1], '|', r.get('count'), 'of', r.get('inputs'), '| moved', r.get('moved'), r.get('kinds'), '|', r.get('verdict'), r.get('stage') or '', 'strong' if r.get('strong') else '', 'UNSTEADY' if r.get('unsteady') else '', r.get('killed'), r.get('mutants'), '|', (r.get('first') or [''])[0], r.get('error') or '', flush=True)
    json.dump(rows, open(out, 'w'), indent=1)
