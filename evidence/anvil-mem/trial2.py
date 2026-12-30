"""Trials A-MEM2 and A-MEM3 (owner 30 Dec 2026: "trial first"), measured together, nothing stored.
A-MEM2  the sanitized C compiled with -fmax-type-align=1 (ANVIL_ALIGN1=1 in the dev copy): every read through a pointer
        counts as possibly unaligned, so the sanitizer checks both ends of it. `struck` = inputs the stored oracle counts
        as inside the contract on which this C stops.
A-MEM3  `second`: the plain Rust linked with the sanitized compilation of the same C; an input counts against the Rust
        when it differs there in two runs while the sanitized C alone gives the stored answer in two runs.
Sets: hit (the functions of A-MEM1), verified (a seeded sample), plant / real (the checker's controls: known wrong).
    cd <dev copy with the ALIGN1 switch and check-variant.patch> && python3 -B .../trial2.py OUT.json [SAMPLE]
Written with AI assistance (Claude)."""
import sys, os, json, tempfile, time, random, multiprocessing as mp
from pathlib import Path
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'
from anvil import check, oracle as O, census, controls
from anvil.oracle import run_driver, SAN_ENV, link, linkflags
from anvil.pipeline import load_config
from anvil.store import Store
OUT = Path('out/anvil'); G = {}


def one(job):
    label, key, kind, src = job
    if not G:
        cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
        G.update(units=O.Units(corpus, OUT / 'objcache'), store=Store(OUT / 'state'), fns={f['key']: f for f in census.load(corpus)})
    r = dict(label=label, key=key, kind=kind); t0 = time.time()
    try:
        it = G['store'].item(key); rec = G['fns'][key]; d = it['data']
        if not d.get('oracle'):
            return dict(r, outcome='no oracle now')
        o = G['store'].get_json(d['oracle']); units = G['units']
        with tempfile.TemporaryDirectory(dir=os.environ.get('ANVIL_SCRATCH') or '/tmp') as T:
            w = Path(T); check.prepare(o, units, rec, w); o, _ = check.settle(o, w)
            cl = check._closure(o, units, rec, w); lf = ['-DSAN', *linkflags(o['contract']), w / 'drv.c', w / 'shim.c']
            exes = {}
            for a in ('0', '1'):
                os.environ['ANVIL_ALIGN1'] = a
                ok, undef, err = link(units, cl.objects('san'), lf, w / f'drv_san{a}', w, 'san')
                if not ok:
                    return dict(r, outcome=f'sanitized C (align {a}) not linked', why=err[-200:])
            os.environ['ANVIL_ALIGN1'] = '0'
            t1 = time.time()
            px, v, _ = check.build_candidate(o, units, rec, src, w, 'p')
            if v is not None:
                return dict(r, outcome='Rust not built: ' + (v.get('stage') or ''))
            t2 = time.time()
            sx, v, _ = check.build_candidate(o, units, rec, src, w, 's', variant='san')
            if v is not None:
                return dict(r, outcome='Rust not built against the sanitized C: ' + (v.get('stage') or ''))
            n = valid = struck = other = plain_bad = second = second_after = 0; ex = []
            for name in ('tune', 'held'):
                exp = o[name + '_expected']; vec = w / f'{name}.bin'; L = len(exp)
                run = lambda exe, tag, env=SAN_ENV: run_driver(exe, vec, w / f'{name}.{tag}.out', L, timeout=600, env=env)
                c0a, c0b, c1 = run(w / 'drv_san0', 'c0a'), run(w / 'drv_san0', 'c0b'), run(w / 'drv_san1', 'c1')
                gp = run(px, 'gp', None); gs1, gs2 = run(sx, 'gs1'), run(sx, 'gs2')
                for i, e in enumerate(exp):
                    n += 1
                    if e == '~':
                        continue
                    valid += 1
                    st = c1[i].startswith('!') and not c0a[i].startswith('!')
                    struck += st; other += (not st and c1[i] != c0a[i])
                    pb = gp[i] != e; plain_bad += pb
                    sb = (not pb) and c0a[i] == e and c0b[i] == e and gs1[i] != e and gs2[i] != e
                    second += sb; second_after += sb and not st
                    if sb and len(ex) < 2:
                        ex.append(dict(set=name, i=i, exp=e[:60], rust=gs1[i][:60], struck=bool(st)))
            r.update(outcome='ok', state=it['state'], variant=o['contract'].get('variant', ''), inputs=n, valid=valid, struck=struck, c_other=other,
                     plain_bad=plain_bad, second=second, second_after=second_after, ex=ex, secs_second=round(time.time() - t2, 1), secs=round(time.time() - t0, 1))
    except Exception as e:
        r.update(outcome='skipped', why=f'{type(e).__name__}: {e}'[:300])
    return r


if __name__ == '__main__':
    out = sys.argv[1]; sample = int(sys.argv[2]) if len(sys.argv) > 2 else 300
    store = Store(OUT / 'state'); jobs = []
    E = Path(__file__).parent
    for k in (E / 'hit-keys-103.txt').read_text().split('\n'):
        if k:
            d = store.item(k)['data']; h = (d.get('result') or {}).get('rust') or d.get('cand')
            if h: jobs.append(('hit', k, '', store.get(h).decode()))
    items = sorted((it for it in store.select(state='verified', limit=10 ** 9) if (it['data'].get('result') or {}).get('rust')), key=lambda it: it['key'])
    random.Random(3012).shuffle(items)
    for it in items[:sample]:
        jobs.append(('verified', it['key'], '', store.get(it['data']['result']['rust']).decode()))
    for label, key, kind, text, _ in controls.jobs(store, planted=300):
        jobs.append((label.split()[0], key, kind, text))
    if os.environ.get('FIRST'):
        jobs = jobs[::max(1, len(jobs) // int(os.environ['FIRST']))]
    print(len(jobs), 'jobs', flush=True); rows = []
    with mp.get_context('spawn').Pool(int(os.environ.get('PROCS', 8)), maxtasksperchild=20) as p:
        for r in p.imap_unordered(one, jobs):
            rows.append(r)
            print(len(rows), len(jobs), r['label'], r['key'], r['outcome'], r.get('valid'), 'struck', r.get('struck'), 'plain_bad', r.get('plain_bad'), 'second', r.get('second'), r.get('second_after'), r.get('secs'), r.get('why', ''), flush=True)
            if len(rows) % 100 == 0:
                json.dump(rows, open(out + '.part', 'w'))
    json.dump(sorted(rows, key=lambda r: (r['label'], r['key'])), open(out, 'w'), indent=1)
