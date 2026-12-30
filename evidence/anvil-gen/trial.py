#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""A-GEN1 trial (30 Dec 2026): the checker with and without the tier `vary` on stored results. Reads the store, writes nothing to it.
    PROCS=28 python3 -B evidence/anvil-gen/trial.py OUT.json suspects|weak:N|verified:N [arms]      (from the root of a copy with out -> the store)
arms: comma list of off,on (default both). Written with AI assistance (Claude)."""
import hashlib, json, multiprocessing as mp, os, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from anvil import check, census, oracle as O
from anvil.pipeline import load_config
from anvil.store import Store
OUT = ROOT / 'out/anvil'; G = {}
ARMS = (sys.argv[3] if len(sys.argv) > 3 else 'off,on').split(',')


def one(key):
    if not G:
        cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
        G.update(units=O.Units(corpus, OUT / 'objcache'), store=Store(OUT / 'state'), fns={f['key']: f for f in census.load(corpus)}, mutants=cfg['mutants'])
    r = dict(key=key); t0 = time.time()
    try:
        it = G['store'].item(key); d = it['data']; rec = G['fns'][key]
        o = G['store'].get_json(d['oracle']); src = G['store'].get(d['result']['rust']).decode()
        r['state'] = it['state']; r['world'] = bool(o['contract'].get('world'))
        r['stored'] = {k: d['result'].get(k) for k in ('killed', 'mutants', 'strong')}
        for arm in ARMS:
            os.environ['ANVIL_VARY'] = '1' if arm == 'on' else '0'
            with tempfile.TemporaryDirectory(dir=os.environ.get('ANVIL_SCRATCH') or '/tmp') as T:
                os.environ['ANVIL_KEPT'] = T + '/kept'
                t = time.time()
                try:
                    v = check.check(o, G['units'], rec, src, Path(T) / 'w', mutants=G['mutants'])
                    s = v.get('stats') or {}
                    r[arm] = dict(passed=v.passed, stage=v.get('stage'), feedback=(v.get('feedback') or '')[:1500] + ' [...] ' + (v.get('feedback') or '')[-2500:], killed=s.get('killed'), mutants=s.get('mutants'), strong=s.get('strong'),
                                  varied=s.get('varied'), failed=v.get('failed'), of=v.get('of'), secs=round(time.time() - t, 1))
                except Exception as e:
                    r[arm] = dict(error=f'{type(e).__name__}: {e}'[:300], secs=round(time.time() - t, 1))
    except Exception as e:
        r['error'] = f'{type(e).__name__}: {e}'[:300]
    r['secs'] = round(time.time() - t0, 1)
    return r


def summary(rows):
    out = dict(functions=len(rows))
    for arm in ARMS:
        ok = [r[arm] for r in rows if arm in r and 'error' not in r[arm]]
        out[arm] = dict(judged=len(ok), errors=sum(1 for r in rows if arm not in r or 'error' in r[arm]), refused=sum(1 for a in ok if not a['passed']),
                        strong=sum(1 for a in ok if a['passed'] and a['strong']), weak=sum(1 for a in ok if a['passed'] and not a['strong']),
                        killed=sum(a['killed'] or 0 for a in ok if a['passed']), mutants=sum(a['mutants'] or 0 for a in ok if a['passed']),
                        varied_inputs=sum(a['varied'] or 0 for a in ok), secs=round(sum(a['secs'] for a in ok)))
    return out


if __name__ == '__main__':
    what = sys.argv[2]; store = Store(OUT / 'state')
    if what == 'suspects':
        keys = [r['key'] for r in json.loads((OUT.resolve().parent.parent / 'evidence/anvil-address/preempt.json').read_text()) if not r['check'] and r.get('c_calls_it')]
    else:
        state, n = what.split(':')
        keys = [it['key'] for it in store.select(state=state, limit=10 ** 9) if (it['data'].get('result') or {}).get('rust') and it['data'].get('oracle')]
        if state == 'weak':
            keys = [k for k in keys if 'damaged copies' in store.item(k)['reason']]
        keys = sorted(keys, key=lambda k: hashlib.sha256(('gen1' + k).encode()).hexdigest())
        if os.environ.get('WORLD'):      # only functions with objects behind their pointers: the tier does nothing for the others
            keys = [k for k in keys if store.get_json(store.item(k)['data']['oracle'])['contract'].get('world')][:int(n)]
        keys = keys[:int(n)]
    store.db.close()
    rows = []; out = Path(sys.argv[1])
    with mp.get_context('spawn').Pool(int(os.environ.get('PROCS', 3))) as pool:
        for i, r in enumerate(pool.imap_unordered(one, keys), 1):
            rows.append(r)
            print(i, len(keys), r['key'], *(f"| {a} {'ERR' if 'error' in r.get(a, {'error': 1}) else ('pass' if r[a]['passed'] else 'REFUSED')} {r.get(a, {}).get('killed')}/{r.get(a, {}).get('mutants')} {r.get(a, {}).get('secs')}s" for a in ARMS), r.get('error', ''), flush=True)
            if i % 10 == 0 or i == len(keys):
                tmp = out.with_suffix('.tmp'); tmp.write_text(json.dumps(dict(summary=summary(rows), rows=rows), indent=1)); os.replace(tmp, out)
    print(json.dumps(summary(rows), indent=1))
