#!/usr/bin/env python3
"""A-WKIN1 trial: for N weak results, does a model's list of values tell the surviving damaged copies apart?
Two arms per function, each a full run of the checker with one more tier at its end: `control` (600 more generated
inputs) and `haiku` (600 inputs generated around the values Haiku names, one call). Reads the store, writes nothing to it.
    PROCS=3 python3 -B evidence/anvil-telling/trial.py OUT.json N [MODEL]      (from the repository root)"""
import hashlib, json, multiprocessing as mp, os, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from anvil import check, census, context, oracle as O, telling, translate
from anvil.pipeline import load_config
from anvil.store import Store
OUT = ROOT / 'out/anvil'; G = {}
SINCE = time.mktime(time.strptime('2026-12-29 07:10', '%Y-%m-%d %H:%M'))      # judged weak by 0.6.3
MODEL = sys.argv[3] if len(sys.argv) > 3 else 'haiku'


def one(key):
    if not G:
        cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
        G.update(corpus=corpus, units=O.Units(corpus, OUT / 'objcache'), store=Store(OUT / 'state'), fns={f['key']: f for f in census.load(corpus)},
                 provider=translate.Claude(), mutants=cfg['mutants'])
    r = dict(key=key); t0 = time.time()
    try:
        it = G['store'].item(key); d = it['data']; rec = G['fns'][key]
        o = G['store'].get_json(d['oracle']); src = G['store'].get(d['result']['rust']).decode()
        r['stored'] = {k: d['result'].get(k) for k in ('killed', 'mutants', 'strong')}; r['reason'] = it['reason']
        for arm in ('control', 'haiku'):
            note = {}
            last = telling.control(note) if arm == 'control' else telling.told(G['provider'], MODEL, context.original(G['corpus'], rec) or '', note)
            last.__name__ = 'told'
            with tempfile.TemporaryDirectory(dir=os.environ.get('ANVIL_SCRATCH') or '/tmp') as T:
                os.environ['ANVIL_KEPT'] = T + '/kept'
                t = time.time()
                v = check.check(o, G['units'], rec, src, Path(T) / 'w', mutants=G['mutants'], last=last)
            s = v.get('stats') or {}
            before = s.get('last_before') or [s.get('killed'), None]
            r[arm] = dict(passed=v.passed, stage=v.get('stage'), feedback=(v.get('feedback') or '')[:300], killed=s.get('killed'), mutants=s.get('mutants'), strong=s.get('strong'),
                          inputs=s.get('last'), killed_before=before[0], alive_before=before[1],
                          gained=(s.get('killed') - before[0]) if s.get('killed') is not None and before[0] is not None else None, secs=round(time.time() - t, 1), **note)
    except Exception as e:
        r['error'] = f'{type(e).__name__}: {e}'[:300]
    r['secs'] = round(time.time() - t0, 1)
    return r


def summary(rows):
    ok = [r for r in rows if 'haiku' in r and 'control' in r]
    out = dict(functions=len(rows), judged=len(ok), errors=len(rows) - len(ok))
    for arm in ('control', 'haiku'):
        had = [r for r in ok if r[arm]['alive_before']]
        out[arm] = dict(had_survivors=len(had), survivors=sum(r[arm]['alive_before'] for r in had), told=sum(r[arm]['gained'] or 0 for r in had),
                        functions_with_a_gain=sum(1 for r in had if r[arm]['gained']), now_strong=sum(1 for r in ok if r[arm]['passed'] and r[arm]['strong']),
                        translation_shown_wrong=sum(1 for r in ok if not r[arm]['passed']))
    out['haiku']['calls'] = sum(1 for r in ok if r['haiku'].get('asked')); out['haiku']['no_values'] = sum(1 for r in ok if r['haiku'].get('asked') and not r['haiku'].get('values') and not r['haiku'].get('strings'))
    return out


if __name__ == '__main__':
    store = Store(OUT / 'state'); n = int(sys.argv[2])
    keys = [it['key'] for it in store.select(state='weak', limit=10 ** 9) if (it['data'].get('result') or {}).get('rust') and it['data'].get('oracle')
            and 'damaged copies' in it['reason']]
    upd = dict(store.db.execute("SELECT key,updated FROM items WHERE state='weak'").fetchall())
    keys = sorted((k for k in keys if upd[k] > SINCE), key=lambda k: hashlib.sha256(k.encode()).hexdigest())[:n]
    store.db.close()
    rows = []; out = Path(sys.argv[1])
    with mp.get_context('spawn').Pool(int(os.environ.get('PROCS', 3))) as pool:
        for i, r in enumerate(pool.imap_unordered(one, keys), 1):
            rows.append(r)
            h, c = r.get('haiku') or {}, r.get('control') or {}
            print(i, len(keys), r['key'], '| control', c.get('gained'), 'of', c.get('alive_before'), '| haiku', h.get('gained'), 'of', h.get('alive_before'),
                  '| strong', c.get('strong'), h.get('strong'), r.get('error', ''), flush=True)
            if i % 10 == 0 or i == len(keys):
                tmp = out.with_suffix('.tmp'); tmp.write_text(json.dumps(dict(summary=summary(rows), rows=rows), indent=1)); os.replace(tmp, out)
    print(json.dumps(summary(rows), indent=1))
