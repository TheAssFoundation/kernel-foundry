# SPDX-License-Identifier: GPL-2.0-only
"""A-WFIX1: do functions whose test program changed text (they have a variable of the unit itself) still get the same
test? Run once in a checkout of the code before and once in today's (the current folder decides which code runs):
    python3 -B /path/evidence/anvil-walk2/same_answers.py make SAME-DRIVERS.json OUT.json JOBS
    python3 -B evidence/anvil-walk2/same_answers.py compare BEFORE.json AFTER.json
Walk and solver off: the contracts Anvil makes itself are what changed. Stores nothing. Written with AI assistance (Claude)."""
import sys, os, json, hashlib, tempfile
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, os.getcwd()); os.environ.update(RUSTC_BOOTSTRAP='1', ANVIL_WALK='0', ANVIL_KLEE='0')
OUT = Path('out/anvil')


def one(key):
    from anvil import oracle as O, census, context
    from anvil.pipeline import load_config
    corpus = OUT / 'corpus' / load_config(OUT)['corpus']
    rec = next(f for f in census.load(corpus) if f['key'] == key)
    try:
        with tempfile.TemporaryDirectory(dir='/tmp') as T:
            o = O.build(rec, O.Units(corpus, OUT / 'objcache'), Path(T), context.original(corpus, rec) or '', key=key)
        ex = o['tune_expected']
        return dict(key=key, variant=o['contract'].get('variant', ''), count=sum(e != '~' for e in ex),
                    answers=hashlib.sha256(json.dumps(ex).encode()).hexdigest()[:16])
    except Exception as e:
        return dict(key=key, why=type(e).__name__ + ': ' + str(e)[:160])


def main():
    if sys.argv[1] == 'make':
        keys = sorted({r['key'] for r in json.load(open(sys.argv[2])) if r['own_variable']})
        with ProcessPoolExecutor(int(sys.argv[4])) as ex: rows = list(ex.map(one, keys))
        json.dump(rows, open(sys.argv[3], 'w'), indent=1); print(len(rows), 'functions,', sum('why' not in r for r in rows), 'with a test')
    else:
        a = {r['key']: r for r in json.load(open(sys.argv[2]))}; b = {r['key']: r for r in json.load(open(sys.argv[3]))}
        same = [k for k in a if a[k] == b[k]]; print(f'{len(a)} functions with a variable of the unit itself: {len(same)} the same before and after')
        for k in a:
            if a[k] != b[k]: print(' ', k, '\n    before:', {x: y for x, y in a[k].items() if x != 'key'}, '\n    after: ', {x: y for x, y in b[k].items() if x != 'key'})


if __name__ == '__main__':
    main()
