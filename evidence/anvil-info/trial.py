# SPDX-License-Identifier: GPL-2.0-only
"""28 Dec 2026, A-INFO1: does more information help the translator? One first answer per function and arm, judged by
the ordinary checker. Reads the store, writes nothing to it but the cached facts (content-addressed blobs).
  trial.py --dry KEY                      print the new request for one function, and the folder's listing
  trial.py OUT.json ARM MODEL KEY...      ARM = old (the request of 0.5: 48k/48k/8k limits, no facts, no folder) | new
(from the repo root)"""
import json, sys, os, tempfile, time, shutil, collections as C
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.dont_write_bytecode = True; sys.path.insert(0, '.')
from anvil import check, census, context, translate, pipeline, store as stores
OUT = Path('out/anvil'); W = '/tmp/opencode/info'
os.environ['ANVIL_SCRATCH'] = W
P = pipeline.Pipeline(OUT, stores.Store(OUT / 'state'))


def request(key, arm, w):
    rec = P.fns[key]; it = P.store.get_item(key) if hasattr(P.store, 'get_item') else next(iter(P.store.select(like=key)))
    d = it['data']; o = P.store.get_json(d['oracle']); row = P.units.rows[rec['tu']]
    original = context.original(P.corpus, rec)
    if arm == 'old':
        return rec, o, translate.build_prompt(rec, o, context.gather(P.corpus, row, rec, 48_000, 48_000, 8_000), original), False, ''
    ctx = context.gather(P.corpus, row, rec)
    brief, _ = P.brief(it, d, rec, o); related = P.accepted(rec, ctx)
    full = context.gather(P.corpus, row, rec, context.EVERYTHING, context.EVERYTHING, context.EVERYTHING)
    notes = '\n\n'.join(x for x in (translate.pointer_notes(o['contract']), translate.world_notes(o, full) if o['contract'].get('world') else '') if x)
    listing = translate.dossier(w, rec, original, full, census.load_i(P.corpus, row['i']), notes, brief, related, [])
    return rec, o, translate.build_prompt(rec, o, ctx, original, None, None, None, brief, related, [], listing), True, listing


def one(a):
    key, arm, model = a; t = time.time()
    w = Path(tempfile.mkdtemp(dir=W)); q = Path(tempfile.mkdtemp(dir=W))
    try:
        rec, o, prompt, lookup, _ = request(key, arm, w)
        meta = dict(key=key, attempt=1, work=str(w), research=False, lookup=lookup)
        reply = translate.Claude().ask(prompt, model, meta)
        code = translate.extract_rust(reply, rec['name'])
        r = dict(key=key, arm=arm, model=model, prompt_chars=len(prompt), tokens=meta.get('tokens'), served_by=meta.get('served_by'), ask_secs=round(time.time() - t, 1))
        if not code:
            return dict(r, verdict='fail', stage='reply', feedback=reply[:300])
        v = check.check(o, P.units, rec, code, q, mutants=8); st = v.get('stats') or {}
        return dict(r, verdict=v['verdict'], stage=v.get('stage'), strong=st.get('strong'), feedback=(v.get('feedback') or '')[:400], secs=round(time.time() - t, 1), rust=code)
    except Exception as e:
        return dict(key=key, arm=arm, model=model, verdict='error', stage=type(e).__name__, feedback=str(e)[:300])
    finally:
        shutil.rmtree(w, ignore_errors=True); shutil.rmtree(q, ignore_errors=True)


if __name__ == '__main__':
    os.makedirs(W, exist_ok=True)
    if sys.argv[1] == '--dry':
        w = Path(tempfile.mkdtemp(dir=W)); rec, o, prompt, _, listing = request(sys.argv[2], 'new', w)
        old = request(sys.argv[2], 'old', w)[2]
        print(prompt); print('=' * 30, 'request', len(prompt), 'characters; the request of 0.5:', len(old)); os.system(f'ls -la {w} {w}/accepted 2>/dev/null | head -40'); sys.exit()
    out, arm, model, keys = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
    if len(keys) == 1 and os.path.exists(keys[0]):
        keys = json.load(open(keys[0]))
    r = []
    with ThreadPoolExecutor(3) as ex:
        for x in ex.map(one, [(k, arm, model) for k in keys]):
            r.append(x); json.dump(r, open(out + '.tmp', 'w'), indent=0); os.replace(out + '.tmp', out)
            print(x['key'], x['verdict'], x.get('stage'), x.get('strong'), x.get('prompt_chars'), x.get('tokens'), flush=True)
    print(arm, model, len(r), C.Counter((x['verdict'], x.get('stage'), x.get('strong')) for x in r))
