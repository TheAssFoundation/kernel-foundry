"""A-DECL1: the two tests for "declared wider than the C" on stored translations: the declaration check alone
(ANVIL_TRAPS=decl, ANVIL_JUNK=0) and the running test alone (ANVIL_TRAPS=0). Reads the store, stores nothing.
    python3 -B evidence/anvil-decl/junk_try.py OUT.json JOBS N SEED [KEY...]     N random verified results plus the named ones
Written with AI assistance (Claude)."""
import sys, os, json, tempfile, random, collections, time
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'
OUT = Path('out/anvil')


def one(key):
    from anvil import oracle as O, census, check
    from anvil.store import Store
    from anvil.pipeline import load_config
    corpus = OUT / 'corpus' / load_config(OUT)['corpus']
    units = O.Units(corpus, OUT / 'objcache'); store = Store(OUT / 'state')
    rec = next((f for f in census.load(corpus) if f['key'] == key), None); it = store.item(key)
    row = dict(key=key, state=it['state'] if it else None); d = (it or {}).get('data') or {}
    ref = (d.get('result') or {}).get('rust') or d.get('cand')
    if rec is None or not ref or not d.get('oracle'):
        row['why'] = 'no stored test or translation'; return row
    src = store.get(ref).decode() if len(ref) == 64 else ref; o = store.get_json(d['oracle'])
    for mode, env in (('declaration', dict(ANVIL_TRAPS='decl', ANVIL_JUNK='0')), ('running', dict(ANVIL_TRAPS='0', ANVIL_JUNK='1'))):
        os.environ.update(env); t = time.time()
        try:
            with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
                os.environ['ANVIL_SCRATCH'] = T
                if mode == 'declaration':
                    p = check.trap_problem(units, rec, src, only={'decl'})
                else:
                    w = Path(T) / 'w'; check.prepare(o, units, rec, w)
                    o2, _ = check.settle(o, w)
                    p = check.junk_problem(o2, units, rec, src, w)
            row[mode] = (p or '')[:300]
        except Exception as e:
            row[mode] = 'ERROR ' + f'{type(e).__name__}: {e}'[:200]
        row[mode + '_secs'] = round(time.time() - t, 1)
    return row


if __name__ == '__main__':
    from anvil.store import Store
    out, jobs, n, seed, named = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5:]
    keys = sorted(it['key'] for it in Store(OUT / 'state').select(state='verified', limit=10 ** 9))
    keys = named + [k for k in random.Random(seed).sample(keys, n) if k not in named]
    rows = []
    with ProcessPoolExecutor(jobs) as ex:
        for f in as_completed([ex.submit(one, k) for k in keys]):
            r = f.result(); rows.append(r); json.dump(rows, open(out, 'w'), indent=1)
            if r.get('declaration') or r.get('running') or r['key'] in named:
                print(r['key'], '| declaration:', (r.get('declaration') or 'passes')[:110], '| running:', (r.get('running') or 'passes')[:110], flush=True)
    c = collections.Counter(('refused' if r.get('declaration') else 'passes', 'ERROR' if (r.get('running') or '').startswith('ERROR') else 'refused' if r.get('running') else 'passes') for r in rows if 'why' not in r)
    print(f'\n{len(rows)} stored translations ({len(named)} named); (declaration check, running test):', dict(c))
    print('seconds for the running test: median', sorted(r.get('running_secs', 0) for r in rows)[len(rows) // 2])
