# SPDX-License-Identifier: GPL-2.0-only
"""A-WFIX1: which test programs (drivers) does the walker-fixes patch change? For a seeded sample of functions with a
verified translation plus the 30 trial functions, every contract Anvil tries itself (walk and solver off) is given to
the worlddrv.py of a git revision and to today's. The handoff says: only drivers with a variable of the unit itself
(a global the test does not define) change their text. Stores nothing.
    python3 -B evidence/anvil-walk2/same_drivers2.py REV N SEED JOBS OUT.json
Written with AI assistance (Claude)."""
import sys, os, json, random, sqlite3, subprocess, tempfile, types
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, os.getcwd()); os.environ.update(RUSTC_BOOTSTRAP='1', ANVIL_WALK='0', ANVIL_KLEE='0')
OUT = Path('out/anvil')


def cands(key):
    from anvil import oracle as O, census, context
    from anvil.pipeline import load_config
    corpus = OUT / 'corpus' / load_config(OUT)['corpus']
    seen = []; real = O._vote
    def spy(cs, *a, **k):
        seen.extend(cs); return real(cs, *a, **k)
    O._vote = spy
    rec = next(f for f in census.load(corpus) if f['key'] == key)
    try:
        with tempfile.TemporaryDirectory(dir='/tmp') as T:
            O.build(rec, O.Units(corpus, OUT / 'objcache'), Path(T), context.original(corpus, rec) or '', key=key)
    except Exception:
        pass
    return key, seen


if __name__ == '__main__':
    rev, n, seed, jobs, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
    d = sqlite3.connect(f'file:{OUT}/state/anvil.sqlite?mode=ro', uri=True)
    keys = sorted(k for k, in d.execute("select key from items where state='verified'"))
    keys = random.Random(seed).sample(keys, n) + open('evidence/anvil-smatch/trial-keys-30.txt').read().split()
    from anvil import worlddrv as new, oracle
    old = types.ModuleType('anvil.worlddrv_old'); old.__package__ = 'anvil'
    exec(compile(subprocess.run(['git', 'show', rev + ':anvil/worlddrv.py'], capture_output=True, text=True, check=True).stdout, 'old', 'exec'), old.__dict__)
    rows = []; total = same = own = wrong = 0
    with ProcessPoolExecutor(jobs) as ex:
        for key, cs in ex.map(cands, keys):
            for c in cs:
                if 'world' not in c: continue
                total += 1; eq = old.generate(c, 'kc_f') == new.generate(c, 'kc_f')
                has = any(not g['define'] for g in c['world']['globals'])
                same += eq; own += has; wrong += (not eq and not has) or (eq and has)
                rows.append(dict(key=key, variant=c.get('variant'), same=eq, own_variable=has))
    json.dump(rows, open(out, 'w'), indent=1)
    print(f'{total} contracts of {len(keys)} functions: {same} give the same test program as {rev}; {total - same} differ; '
          f'{own} have a variable of the unit itself; {wrong} break the rule "differs exactly when it has one"')
    sys.exit(1 if wrong or not total else 0)
