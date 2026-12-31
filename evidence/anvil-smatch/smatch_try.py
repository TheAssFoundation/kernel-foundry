"""A-SM4: set-aside functions that have input values from Smatch, through today's oracle with those values as extra
inputs and as the contract `+known` (anvil/smatch.py). Reads the store's corpus, stores nothing.
    python3 -B evidence/anvil-smatch/smatch_try.py pick N SEED SETASIDE.json > KEYS.txt     (a seeded sample)
    python3 -B evidence/anvil-smatch/smatch_try.py OUT.json JOBS @KEYS.txt
Run it once with ANVIL_SMATCH=0 too: the difference is what Smatch's values did. ANVIL_KLEE=0 keeps the solver out.
Written with AI assistance (Claude)."""
import sys, os, json, re, tempfile, collections, time, random
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'
OUT = Path('out/anvil')


def corpus_dir():
    from anvil.pipeline import load_config
    return OUT / 'corpus' / load_config(OUT)['corpus']


def one(key):
    from anvil import oracle as O, census, context, smatch
    corpus = corpus_dir()
    units = O.Units(corpus, OUT / 'objcache')
    global FNS
    try:
        FNS
    except NameError:
        FNS = {f['key']: f for f in census.load(corpus)}
    rec = FNS[key]; row = dict(key=key); t = time.time()
    try:
        with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
            o = O.build(rec, units, Path(T), context.original(corpus, rec) or '', key=key)
        ex = o['tune_expected']
        row.update(variant=o['contract'].get('variant', ''), inputs=len(ex), count=sum(e != '~' for e in ex), distinct=len({e for e in ex if e != '~'}),
                   held=o['stats']['held'], held_count=o['stats']['held_valid'], known=o['contract'].get('known') or [])
    except Exception as e:
        row['why'] = type(e).__name__ + ': ' + str(e)[:400]
    row['secs'] = round(time.time() - t, 1)
    return row


if __name__ == '__main__':
    if sys.argv[1] == 'pick':
        from anvil import smatch
        n, seed, aside = int(sys.argv[2]), sys.argv[3], json.load(open(sys.argv[4]))
        rows = smatch.load(corpus_dir())
        have = sorted(a['key'] for a in aside if any(smatch.says_something(smatch.ranges(v)) for _, k, vs in rows.get(a['key'], {}).get('in', []) for v in vs))
        print(f'{len(aside)} set aside, {len(have)} with input values from Smatch that say more than "anything"', file=sys.stderr)
        print('\n'.join(sorted(random.Random(seed).sample(have, n)))); sys.exit()
    out, jobs, keys = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
    if keys and keys[0].startswith('@'):
        keys = [l.strip() for l in Path(keys[0][1:]).read_text().split('\n') if l.strip()]
    rows = []
    with ProcessPoolExecutor(jobs) as ex:
        fs = [ex.submit(one, k) for k in keys]
        for f in as_completed(fs):
            r = f.result(); rows.append(r); json.dump(rows, open(out, 'w'), indent=1)
            print(r['key'].split('::')[1], '|', r.get('why') or f"{r['variant']}: {r['count']} of {r['inputs']} count, {r['distinct']} answers, held {r['held_count']} of {r['held']}, hints {len(r['known'])}", '|', r['secs'], 's', flush=True)
    got = [r for r in rows if 'why' not in r]
    print(f"\n{len(rows)} functions: {len(got)} get a test; through Smatch's values alone (+known) {sum('+known' in r['variant'] for r in got)}")
    c = collections.Counter(re.sub(r'\d+', 'N', r['why'])[:110] for r in rows if 'why' in r)
    for k, n in c.most_common(25):
        print(f'{n:6}  {k}')
