"""A-KLEE1: functions without a clean input, through today's oracle with the solver as the last fallback (anvil/solve.py).
Reads the store's corpus, stores nothing.
    python3 -B evidence/anvil-unt/solve_try.py OUT.json JOBS KEY...        (or @FILE with one key per line)
Per function: the contract, how many inputs count, how many different answers; or why there is still none.
Written with AI assistance (Claude)."""
import sys, os, json, re, tempfile, collections, time
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'
OUT = Path('out/anvil')


def one(key):
    from anvil import oracle as O, census, context
    from anvil.pipeline import load_config
    cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
    units = O.Units(corpus, OUT / 'objcache')
    global FNS
    try:
        FNS
    except NameError:
        FNS = {f['key']: f for f in census.load(corpus)}
    rec = FNS[key]; row = dict(key=key); t = time.time()
    try:
        with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
            o = O.build(rec, units, Path(T), context.original(corpus, rec) or '', key=key)
        ex = o['tune_expected']
        row.update(variant=o['contract'].get('variant', ''), inputs=len(ex), count=sum(e != '~' for e in ex), distinct=len({e for e in ex if e != '~'}),
                   held=o['stats']['held'], held_count=o['stats']['held_valid'], solver=o['stats'].get('solver'))
    except Exception as e:
        row['why'] = type(e).__name__ + ': ' + str(e)[:400]
    row['secs'] = round(time.time() - t, 1)
    return row


if __name__ == '__main__':
    out, jobs, keys = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
    if keys and keys[0].startswith('@'):
        keys = [l.strip() for l in Path(keys[0][1:]).read_text().split('\n') if l.strip()]
    rows = []
    with ProcessPoolExecutor(jobs) as ex:
        fs = [ex.submit(one, k) for k in keys]
        for f in as_completed(fs):
            r = f.result(); rows.append(r); json.dump(rows, open(out, 'w'), indent=1)
            print(r['key'].split('::')[1], '|', r.get('why') or f"{r['variant']}: {r['count']} of {r['inputs']} count, {r['distinct']} answers, held {r['held_count']} of {r['held']}, solver {r['solver']}", '|', r['secs'], 's', flush=True)
    got = [r for r in rows if 'why' not in r]
    print(f"\n{len(rows)} functions: {len(got)} get a test; through the solver {sum('+solved' in r['variant'] for r in got)}")
    c = collections.Counter(re.sub(r'\d+', 'N', re.sub(r'\(the solver walked.*?returned on none.*', '(the solver: the C returned on no path)', r['why']))[:110] for r in rows if 'why' in r)
    for k, n in c.most_common(25):
        print(f'{n:6}  {k}')
