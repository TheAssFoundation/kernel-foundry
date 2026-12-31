"""A-THIN1: verified results that rest on a thin test (one answer of the C, more than a tenth of the inputs struck),
judged again by hand with a table of several entries (oracle.widened, 0.6.9). Reads the store, writes only compiled
objects into the object cache; stores nothing.
    python3 -B evidence/anvil-thin/trial.py OUT.json [JOBS] [KEY...]
Per function: the oracle as before (ANVIL_THIN=0), whether it is thin today, the widened oracle, and the stored Rust
checked against the widened one.
Written with AI assistance (Claude)."""
import sys, os, json, tempfile, collections
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'
OUT = Path('out/anvil')


def num(o):
    ex = o['tune_expected']; ok = [e for e in ex if e != '~']
    return dict(variant=o['contract'].get('variant', ''), inputs=len(ex), count=len(ok), distinct=len(set(ok)))


def one(key):
    from anvil import check, oracle as O, census, context
    from anvil.pipeline import load_config
    from anvil.store import Store
    cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
    units = O.Units(corpus, OUT / 'objcache'); store = Store(OUT / 'state')
    rec = next(f for f in census.load(corpus) if f['key'] == key)
    it = store.item(key); d = it['data'] or {}; row = dict(key=key, stored=it['state'])
    fn = context.original(corpus, rec) or ''
    try:
        os.environ['ANVIL_THIN'] = '0'
        with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
            old = O.build(rec, units, Path(T), fn, key=key)
        row['before'] = num(old); row['thin'] = O.thin(old)
        if not row['thin']:
            return row
        os.environ['ANVIL_THIN'] = '1'
        with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
            new = O.widened(old, rec, units, Path(T), fn, key)
        row['after'] = num(new); row['widened'] = new is not old
        if new is old:
            return row
        ref = (d.get('result') or {}).get('rust') or d.get('cand')
        src = store.get(ref).decode() if isinstance(ref, str) and len(ref) == 64 else ref
        with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
            b = check.check(old, units, rec, src, Path(T))
        bs = b.get('stats', {}); row['was'] = dict(verdict=b['verdict'], strong=bs.get('strong'), killed=bs.get('killed'), mutants=bs.get('mutants'))
        with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
            v = check.check(new, units, rec, src, Path(T))
        st = v.get('stats', {})
        row.update(verdict=v['verdict'], stage=v.get('stage'), strong=st.get('strong'), killed=st.get('killed'), mutants=st.get('mutants'), feedback=(v.get('feedback') or '')[:600])
    except Exception as e:
        row['error'] = type(e).__name__ + ': ' + str(e)[:300]
    return row


if __name__ == '__main__':
    out = sys.argv[1]; jobs = int(sys.argv[2]) if len(sys.argv) > 2 else 12; keys = sys.argv[3:]
    if not keys:
        from anvil.store import Store
        for i in Store(OUT / 'state').select(state='verified'):
            s = (i['data'] or {}).get('stats') or {}
            if s.get('tune') and s.get('distinct_outputs') == 1 and (s['tune'] - s.get('tune_valid', 0)) * 10 > s['tune']:
                keys.append(i['key'])
    print(len(keys), 'functions', flush=True); rows = []
    with ProcessPoolExecutor(jobs) as ex:
        for r in ex.map(one, keys):
            rows.append(r); json.dump(rows, open(out, 'w'), indent=1)
            print(r['key'].split('::')[1], '|', r.get('before'), '| thin' if r.get('thin') else '| not thin', '|', r.get('after'), '|', 'was', r.get('was'), '| now', r.get('verdict'), r.get('stage') or '', 'strong' if r.get('strong') else '', r.get('killed'), r.get('mutants'), r.get('error') or '', flush=True)
    c = collections.Counter()
    for r in rows:
        c['error' if r.get('error') else 'not thin today' if not r.get('thin') else 'thin, spare bytes test no more' if not r.get('widened') else 'widened: ' + str(r.get('verdict')) + (' strong' if r.get('strong') else ' weak' if r.get('verdict') == 'pass' else '')] += 1
    print(dict(c))
