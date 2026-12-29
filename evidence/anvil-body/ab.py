#!/usr/bin/env python3
"""A-BODY1 (owner, 29 December 2026): "a b test the body thing ... try your way with defining the body then not and
compare the judge". One function, native_save_fl (extern inline: its unit emits no body), through the real pipeline on a
throwaway store, twice: A with ANVIL_GIVE_BODY=1 (it gets a body of its own), B as the engine is now.
    python3 -B evidence/anvil-body/ab.py A|B OUT.json [rungs]        (from the repository root)"""
import json, os, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
arm, out, rungs = sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 2
if arm == 'A':
    os.environ['ANVIL_GIVE_BODY'] = '1'
from anvil.store import Store
from anvil.pipeline import Pipeline, load_config
OUT = ROOT / 'out/anvil'
KEY = 'arch/x86/include/asm/irqflags.h::native_save_fl'
with tempfile.TemporaryDirectory() as t:
    os.environ['ANVIL_SCRATCH'] = t
    os.environ['ANVIL_KEPT'] = t + '/kept'
    store = Store(Path(t) / 'state')
    cfg = load_config(OUT); cfg.update(routes=cfg['routes'][:rungs], workers=4)
    pipe = Pipeline(OUT, store, cfg)
    store.add(KEY, 'new')
    eng = pipe.engine()
    t0 = time.time()
    while time.time() - t0 < 3600:
        eng.run(until_idle=True, horizon=5)
        if store.item(KEY)['state'] in ('verified', 'weak', 'exhausted', 'unsupported'):
            break
        time.sleep(1)
    it = store.item(KEY); d = it['data']
    res = dict(arm=arm, give_body=arm == 'A', state=it['state'], reason=it['reason'], seconds=round(time.time() - t0),
               events=[(k, det) for _, key, k, det in reversed(store.events(200))], history=d.get('history'), stats=d.get('stats'),
               result={k: v for k, v in (d.get('result') or {}).items()}, feedback=d.get('feedback'))
    for name in ('oracle',):
        if d.get(name):
            o = store.get_json(d[name])
            res['contract'] = o.get('contract'); res['oracle_keys'] = sorted(o)
            res['counts'] = {k: len(v) for k, v in o.items() if isinstance(v, list)}
    h = (d.get('result') or {}).get('rust') or d.get('cand')
    if h:
        res['rust'] = store.get(h).decode()
    getattr(pipe.do, "close", lambda: None)()
Path(out).write_text(json.dumps(res, indent=1, default=str))
print(json.dumps({k: res.get(k) for k in ('arm', 'state', 'reason', 'seconds', 'counts')}, default=str)[:600])
