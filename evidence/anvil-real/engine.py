#!/usr/bin/env python3
"""A-REAL1, the engine's side (0.6.6): recorded inputs as Anvil's own inputs, then translation and the check of C against Rust.

    engine.py save PLANS.json RECORDED.json            recordings into out/anvil/real/ (real.save)
    engine.py oracle KEYS OUT.json DIR                 oracle of each function as the engine makes it; kept in DIR
    engine.py judge OUT.json DIR N RESULT.json         first N with an oracle from recordings (VARIANT=+room: with spare bytes): a model translates
                                                       (two tries Haiku, then two Sonnet), Anvil's checker judges
Reads the store's corpus and object cache, writes nothing to the store itself.
"""
import hashlib, json, multiprocessing as mp, os, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from anvil import check, census, context, oracle as O, pool, real, translate
from anvil.pipeline import load_config
OUT = (ROOT / 'out/anvil').resolve(); G = {}
LADDER = ('haiku', 'haiku', 'sonnet', 'sonnet')


def setup():
    if not G:
        cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
        G.update(corpus=corpus, units=O.Units(corpus, OUT / 'objcache'), fns={f['key']: f for f in census.load(corpus)}, mutants=cfg['mutants'])


def name(key):
    return hashlib.sha256(key.encode()).hexdigest()[:24] + '.json'


def oracle_one(job):
    key, folder = job
    setup(); t0 = time.time(); rec = G['fns'][key]
    with tempfile.TemporaryDirectory(dir=os.environ.get('ANVIL_SCRATCH') or '/tmp') as T:
        try:
            o = pool.make_oracle(G['units'], rec, Path(T) / 'w', key)
            o['callable'] = sorted(n for n in {*rec['calls'], *(o['live'] or [])} if n != rec['name'] and any(u in o['units'] for u in G['units'].symbols.get(n, [])))
            (Path(folder) / name(key)).write_text(json.dumps(o))
            r = dict(variant=o['contract'].get('variant'), calls=o['contract'].get('real'), **o['stats'])
        except O.Unsupported as e:
            r = dict(why=str(e)[:200])
        except Exception as e:
            r = dict(why=f'error {type(e).__name__}: {e}'[:300])
    return dict(r, key=key, secs=round(time.time() - t0, 1))


def judge_one(job):
    key, folder = job
    setup(); t0 = time.time(); rec = G['fns'][key]
    o = json.loads((Path(folder) / name(key)).read_text())
    provider = translate.Claude()
    ctx = context.gather(G['corpus'], G['units'].rows[rec['tu']], rec)
    original = context.original(G['corpus'], rec)
    r = dict(key=key, tries=[], tokens=[0, 0]); prev = feedback = None; earlier = []
    for attempt, model in enumerate(LADDER, 1):
        with tempfile.TemporaryDirectory(dir=os.environ.get('ANVIL_SCRATCH') or '/tmp') as T:
            try:
                prompt = translate.build_prompt(rec, o, ctx, original, prev, feedback, None, None, (), earlier[-8:], '')
                meta = dict(key=key, attempt=attempt, work=T + '/ask', research=False, lookup=False)
                Path(meta['work']).mkdir()
                reply = provider.ask(prompt, model, meta)
                tok = meta.get('tokens', [0, 0]); r['tokens'] = [r['tokens'][0] + tok[0], r['tokens'][1] + tok[1]]
                code = translate.extract_rust(reply, rec['name'])
                if not code:
                    r['tries'].append(dict(model=model, stage='reply')); continue
                os.environ['ANVIL_KEPT'] = T + '/kept'
                v = check.check(o, G['units'], rec, code, Path(T) / 'w', mutants=G['mutants'])
            except Exception as e:
                r['tries'].append(dict(model=model, stage='error', said=f'{type(e).__name__}: {e}'[:300])); continue
        s = v.get('stats') or {}
        r['tries'].append(dict(model=model, passed=v.passed, stage=v.get('stage'), said=(v.get('feedback') or '')[:400],
                               **{k: s.get(k) for k in ('killed', 'mutants', 'strong', 'vectors', 'valid') if k in s}))
        if v.passed:
            r.update(passed=True, strong=bool(s.get('strong')), by=model, rust=code, stats=s); break
        if feedback:
            earlier.append(feedback[:900])
        prev, feedback = code, v.get('feedback')
    r['secs'] = round(time.time() - t0, 1)
    return r


def main():
    procs = int(os.environ.get('PROCS', 8)); what = sys.argv[1]
    if what == 'save':
        plans = {p['name']: p for p in json.loads(Path(sys.argv[2]).read_text()) if 'why' not in p}
        hits = {}
        for h in json.loads(Path(sys.argv[3]).read_text())['hits']:
            if h['name'] in plans and h.get('image'):
                hits.setdefault(h['name'], []).append(h)
        n = [real.save(OUT, plans[k]['key'], plans[k], hs) for k, hs in hits.items()]
        print(len(n), 'functions,', sum(n), 'different recorded calls, into', OUT / 'real')
    elif what == 'oracle':
        keys = [k for k in Path(sys.argv[2]).read_text().split('\n') if k]; out = Path(sys.argv[3]); folder = Path(sys.argv[4]); folder.mkdir(parents=True, exist_ok=True)
        rows = []
        with mp.get_context('spawn').Pool(procs) as p:
            for i, r in enumerate(p.imap_unordered(oracle_one, [(k, str(folder)) for k in keys]), 1):
                rows.append(r); print(i, len(keys), r['key'], '|', r.get('why') or f"{r['variant']}: {r['tune_valid']} of {r['tune']} inputs valid, {r['distinct_outputs']} different answers", '|', r['secs'], flush=True)
        ok = [r for r in rows if 'why' not in r]
        out.write_text(json.dumps(dict(functions=len(rows), oracle=len(ok), from_recordings=sum(r['variant'] == 'world+real' for r in ok), rows=sorted(rows, key=lambda r: r['key'])), indent=1))
        print({k: v for k, v in json.loads(out.read_text()).items() if k != 'rows'})
    else:
        rows = [r for r in json.loads(Path(sys.argv[2]).read_text())['rows'] if os.environ.get('VARIANT', 'world+real') in (r.get('variant') or '')][:int(sys.argv[4])]
        out, done = Path(sys.argv[5]), []
        with mp.get_context('spawn').Pool(procs) as p:
            for i, r in enumerate(p.imap_unordered(judge_one, [(r['key'], sys.argv[3]) for r in rows]), 1):
                done.append(r)
                print(i, len(rows), r['key'], '|', ('passed, ' + ('strong' if r['strong'] else 'weak') + ' by ' + r['by']) if r.get('passed') else 'not passed: ' + ' / '.join(str(t.get('stage')) for t in r['tries']), '|', r['secs'], flush=True)
                ok = [r for r in done if r.get('passed')]
                out.write_text(json.dumps(dict(functions=len(done), passed=len(ok), strong=sum(r['strong'] for r in ok), weak=sum(not r['strong'] for r in ok),
                                               tokens=[sum(r['tokens'][0] for r in done), sum(r['tokens'][1] for r in done)], calls=sum(len(r['tries']) for r in done),
                                               rows=sorted(done, key=lambda r: r['key'])), indent=1))
        print({k: v for k, v in json.loads(out.read_text()).items() if k != 'rows'})


if __name__ == '__main__':
    main()
