"""A-SM5: the known-wrong translations (`anvil controls`: real wrong answers and planted defects) against a FRESH test
of each function, judged once without and once with the checker's extra stage of inputs made from Smatch's values
(check.known). A difference is judged twice more: the fuzzer stage has a time budget and can differ by itself. `anvil controls` itself judges with
the stored tests, which have none yet. Only functions whose contract takes a hint are judged: for the others the
two tests are the same. Reads the store, stores nothing.
    python3 -B evidence/anvil-smatch/controls_fresh.py OUT.json JOBS [PLANTED]
Written with AI assistance (Claude)."""
import sys, os, json, tempfile, collections, time
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'; os.environ['ANVIL_KLEE'] = '0'
OUT = Path('out/anvil')
KEPT = os.environ.get('KEPT_ROOT', '/tmp/opencode/smatch-kept')


def one(job):
    key, controls = job
    from anvil import oracle as O, census, context, check, smatch
    from anvil.pipeline import load_config
    corpus = OUT / 'corpus' / load_config(OUT)['corpus']
    units = O.Units(corpus, OUT / 'objcache')
    rec = next(f for f in census.load(corpus) if f['key'] == key)
    row = dict(key=key, controls=[]); t = time.time(); tests = {}
    for mode in ('with', 'without'):
        os.environ['ANVIL_SMATCH'] = '1' if mode == 'with' else '0'; smatch._loaded.clear()
        try:
            with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
                o = O.build(rec, units, Path(T), context.original(corpus, rec) or '', key=key)
        except Exception as e:
            row['why'] = f'{mode}: {type(e).__name__}: {e}'[:200]; return row
        tests[mode] = json.loads(json.dumps(o))
        row[mode] = dict(variant=o['contract'].get('variant'), inputs=len(o['tune_expected']), count=sum(e != '~' for e in o['tune_expected']), held=o['stats']['held'])
        if mode == 'with':
            row['hints'] = o['contract'].get('known') or []
            if not row['hints']:
                row['why'] = 'no hint fits its contract'; return row
    def judge(mode, rust):
        os.environ['ANVIL_SMATCH'] = '1' if mode == 'with' else '0'
        os.environ['ANVIL_KEPT'] = f'{KEPT}/{mode}'      # telling inputs kept per side, both starting empty: neither profits from the other's finds
        try:
            with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
                os.environ['ANVIL_SCRATCH'] = T
                v = check.check(tests[mode], units, rec, rust, Path(T), mutants=8)
            st = v.get('stats') or {}
            return 'refused' if v['verdict'] != 'pass' else 'accepted' if st.get('strong') else 'weak', (v.get('feedback') or '')[:200].replace('\n', ' '), st.get('known')
        except Exception as e:
            return 'skipped', f'{type(e).__name__}: {e}'[:160], None
    for label, origin, rust in controls:
        c = dict(label=label, origin=origin)
        for mode in ('without', 'with'):
            c[mode], c[mode + '_why'], k = judge(mode, rust)
            if mode == 'with':
                c['known_inputs'] = k
        if c['without'] != c['with']:      # the fuzzer has a time budget: is the difference there again?
            c['again'] = [[judge('without', rust)[0], judge('with', rust)[0]] for _ in range(2)]
        row['controls'].append(c)
    row['secs'] = round(time.time() - t, 1)
    return row


if __name__ == '__main__':
    from anvil import controls
    from anvil.store import Store
    out, jobs = sys.argv[1], int(sys.argv[2]); planted = int(sys.argv[3]) if len(sys.argv) > 3 else 200
    by = collections.defaultdict(list)
    for label, key, origin, rust, base in controls.jobs(Store(OUT / 'state'), planted, 1229):
        by[key].append((label, origin, rust))
    rows = []
    with ProcessPoolExecutor(jobs) as ex:
        for f in as_completed([ex.submit(one, j) for j in by.items()]):
            r = f.result(); rows.append(r); json.dump(rows, open(out, 'w'), indent=1)
            print(r['key'], '|', r.get('why') or f"hints {len(r['hints'])}, inputs {r['without']['inputs']} -> {r['with']['inputs']} | " + ', '.join(f"{c['label']} {c['without']}->{c['with']}" for c in r['controls']), flush=True)
    judged = [r for r in rows if r['controls']]
    m = collections.Counter((c['without'], c['with']) for r in judged for c in r['controls'])
    print(f"\n{len(rows)} functions with a known-wrong translation; {len(judged)} of them take a hint from Smatch ({sum(len(r['controls']) for r in judged)} wrong translations)")
    print('no hint or no fresh test:', dict(collections.Counter((r.get('why') or '')[:60] for r in rows if not r['controls'])))
    print('without Smatch -> with:')
    for (a, b), n in sorted(m.items(), key=lambda x: -x[1]):
        print(f'  {a:>9} -> {b:<9} {n}')
    for r in judged:
        for c in r['controls']:
            if c['without'] != c['with']:
                print(' ', r['key'], c['label'], c['origin'], c['without'], '->', c['with'], '| twice more:', c.get('again'), '|', c['with_why'][:120])
