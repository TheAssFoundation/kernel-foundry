# SPDX-License-Identifier: GPL-2.0-only
"""W1 (owner's handoff of 2 January 2027): the same functions through the oracle with the limits Anvil has had and
with the long pass (ANVIL_PATIENT=1: 1,800 s for the walk, the solver, the hunt and the test programs).
Per function: did it get a test, the walk's places, which rule ended the walk, single runs that never ended, seconds.
    ANVIL_PATIENT=... ANVIL_HANGS=FILE python3 -B evidence/anvil-piles/trial_w1.py OUT.json JOBS @KEYS.txt
Reads the store's corpus, stores nothing (the hangs go to the file ANVIL_HANGS names). Written with AI assistance (Claude)."""
import sys, os, json, tempfile, time
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'
OUT = Path('out/anvil')


def one(key):
    from anvil import oracle as O, census, context, walked, patience
    from anvil.pipeline import load_config
    corpus = OUT / 'corpus' / load_config(OUT)['corpus']
    rec = next(f for f in census.load(corpus) if f['key'] == key)
    row = dict(key=key, patient=patience.seconds()); t = time.time(); seen = {}
    real = walked.inputs
    def spy(*a, **k):      # the walk's own facts, whatever becomes of its inputs
        t1 = time.time()
        try:
            r = real(*a, **k); seen.update(r[2]); return r
        except walked.Stop as e:
            seen['stop'] = str(e); raise
        finally:
            seen['walk_step_seconds'] = round(time.time() - t1)
    walked.inputs = spy
    try:
        with tempfile.TemporaryDirectory(dir='/tmp') as T:
            o = O.build(rec, O.Units(corpus, OUT / 'objcache'), Path(T), context.original(corpus, rec) or '', key=key)
        ex = o['tune_expected']
        row.update(variant=o['contract'].get('variant', ''), inputs=len(ex), count=sum(e != '~' for e in ex), distinct=len({e for e in ex if e != '~'}),
                   solver=o['stats'].get('solver'))
    except Exception as e:
        row['why'] = type(e).__name__ + ': ' + str(e)[:700]
    row['walk'] = {k: v for k, v in seen.items() if k not in ('returned', 'in_hand')} or None
    row['secs'] = round(time.time() - t, 1)
    return row


def main():
    out, jobs, keys = sys.argv[1], int(sys.argv[2]), open(sys.argv[3][1:]).read().split()
    rows = []
    with ProcessPoolExecutor(jobs) as ex:
        for f in as_completed([ex.submit(one, k) for k in keys]):
            r = f.result(); rows.append(r)
            w = r.get('walk') or {}
            print(f"{r['key'].split('::')[1]:34} {'TEST ' + r['variant'] if 'why' not in r else 'no test':28} walk {w.get('reached', '-')}/{w.get('places', '-')} ended: {w.get('ended', w.get('stop', '-'))} | {r['secs']} s", flush=True)
            json.dump(sorted(rows, key=lambda r: r['key']), open(out, 'w'), indent=1)


if __name__ == '__main__':
    main()
