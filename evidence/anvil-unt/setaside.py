"""A-UNT3/A-UNT7: the set-aside pile under today's Anvil, by hand: does each function get a test now (under which
contract, how many inputs count, how many different answers), or why not. Reads the store, stores nothing.
    python3 -B evidence/anvil-unt/setaside.py OUT.json [JOBS] [KEY...]
Written with AI assistance (Claude)."""
import sys, os, json, re, tempfile, collections
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'
OUT = Path('out/anvil')


def one(key, was):
    from anvil import oracle as O, census, context
    from anvil.pipeline import load_config
    cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
    units = O.Units(corpus, OUT / 'objcache')
    global FNS
    try:
        FNS
    except NameError:
        FNS = {f['key']: f for f in census.load(corpus)}
    rec = FNS[key]; row = dict(key=key, was=was)
    try:
        with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
            o = O.build(rec, units, Path(T), context.original(corpus, rec) or '', key=key)
        ex = o['tune_expected']
        row.update(variant=o['contract'].get('variant', ''), inputs=len(ex), count=sum(e != '~' for e in ex), distinct=len({e for e in ex if e != '~'}),
                   long=any(p.get('long') for p in o['contract'].get('params', [])))
    except Exception as e:
        row['why'] = type(e).__name__ + ': ' + str(e)[:240]
    return row


def bucket(t):
    t = re.sub(r'\(best \d+% of inputs valid\)', '(best N%)', t)
    t = re.sub(r'needs \S+', 'needs X', t)
    return re.sub(r'(does not link|does not compile for user space|state it does not name|signature: \w+|calls \w+|no body of its own)[:,]?.*', r'\1', t)[:100]


if __name__ == '__main__':
    out = sys.argv[1]; jobs = int(sys.argv[2]) if len(sys.argv) > 2 else 12; keys = sys.argv[3:]
    from anvil.store import Store
    st = Store(OUT / 'state')
    todo = [(k, (st.item(k).get('reason') or '')) for k in keys] or [(i['key'], i.get('reason') or '') for i in st.select(state='unsupported')]
    print(len(todo), 'functions', flush=True); rows = []
    with ProcessPoolExecutor(jobs) as ex:
        for fu in as_completed([ex.submit(one, k, w) for k, w in todo]):
            rows.append(fu.result())
            if len(rows) % 25 == 0:
                json.dump(rows, open(out, 'w'), indent=1); print(len(rows), flush=True)
    json.dump(rows, open(out, 'w'), indent=1)
    got = [r for r in rows if 'variant' in r]
    print(len(got), 'of', len(rows), 'get a test under today\'s Anvil')
    for name, c in (('by contract', collections.Counter(('long buffer, ' if r['long'] else '') + re.sub(r'\+(calm|small|linked|deep)', '', r['variant']) for r in got)),
                    ('by what they were set aside for', collections.Counter(bucket(r['was']) for r in got)),
                    ('one answer only', collections.Counter(r['distinct'] <= 1 for r in got)),
                    ('still without a test, why', collections.Counter(bucket(r['why']) for r in rows if 'why' in r))):
        print('\n' + name)
        for k, n in c.most_common(25):
            print(f'  {n:5}  {k}')
