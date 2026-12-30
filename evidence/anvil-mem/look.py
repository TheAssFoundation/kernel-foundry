"""A-MEM1: every function the memory-error pass reported, looked at one by one. For each: the stored Rust built with
rustc's AddressSanitizer against the sanitized C (as mem_trial.py does), its own inputs asked again, and for the first
input that differs the sanitizer's full report (what was read or written, how far outside which object, the line of the
Rust). Written to one text file a function, with the C and the Rust beside it. Reads the store, changes nothing.
    cd <a copy of the code with check-variant.patch and out -> the store> && python3 -B .../look.py KEYS.txt OUT_DIR
Written with AI assistance (Claude)."""
import sys, os, json, tempfile, time, re, subprocess, multiprocessing as mp
from pathlib import Path
sys.path.insert(0, os.getcwd())
os.environ['RUSTC_BOOTSTRAP'] = '1'
from anvil import check, oracle as O, census, context
from anvil.oracle import run_driver, SAN_ENV
from anvil.pipeline import load_config
from anvil.store import Store
OUT = Path('out/anvil'); G = {}
LOUD = dict(SAN_ENV, ASAN_OPTIONS=SAN_ENV['ASAN_OPTIONS'].replace('symbolize=0', 'symbolize=1').replace('abort_on_error=1', 'abort_on_error=0'))


def one(key):
    if not G:
        cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
        G.update(corpus=corpus, units=O.Units(corpus, OUT / 'objcache'), store=Store(OUT / 'state'), fns={f['key']: f for f in census.load(corpus)})
    r = dict(key=key); t = time.time()
    try:
        it = G['store'].item(key); rec = G['fns'][key]; d = it['data']
        h = (d.get('result') or {}).get('rust') or d.get('cand')
        if not h or not d.get('oracle'):
            return dict(r, outcome='no stored result now', state=it['state'], reason=it['reason'][:200])
        src = G['store'].get(h).decode(); o = G['store'].get_json(d['oracle'])
        r.update(state=it['state'], variant=o['contract'].get('variant', ''), rust=src, c=context.original(G['corpus'], rec) or '')
        with tempfile.TemporaryDirectory(dir=os.environ.get('ANVIL_SCRATCH') or '/tmp') as T:
            w = Path(T)
            check.prepare(o, G['units'], rec, w)
            o, _ = check.settle(o, w)
            exe, verdict, _ = check.build_candidate(o, G['units'], rec, src, w, 'ms', flags=['-Zsanitizer=address', '-g'], variant='san')
            if verdict is not None:
                return dict(r, outcome='not built', why=(verdict.get('stage') or '') + ': ' + (verdict.get('feedback') or '')[:300])
            asked = differ = 0; r['found'] = []
            for name in ('tune', 'held'):
                exp = o[name + '_expected']
                got = run_driver(exe, w / f'{name}.bin', w / f'{name}.ms.out', len(exp), timeout=900, env=SAN_ENV)
                n, bad = check.compare(exp, got); asked += n; differ += len(bad)
                for i in bad[:2]:
                    p = subprocess.run([str(exe), str(w / f'{name}.bin'), 'x', str(i)], capture_output=True, text=True, errors='replace', timeout=120, env=LOUD)
                    rep = p.stderr
                    m = re.search(r'ERROR: AddressSanitizer: ([\w-]+)', rep)
                    r['found'].append(dict(set=name, input=i, c=exp[i][:300], rust=got[i][:300], kind=m.group(1) if m else None, report=rep[:3500], shown=(p.stdout or '')[:1500]))
            r.update(asked=asked, differ=differ, outcome='memory error' if any(f['kind'] for f in r['found']) else 'differs without a report' if differ else 'clean now')
    except Exception as e:
        r.update(outcome='skipped', why=f'{type(e).__name__}: {e}'[:300])
    r['secs'] = round(time.time() - t, 1)
    return r


if __name__ == '__main__':
    keys = [k for k in Path(sys.argv[1]).read_text().split('\n') if k]; out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
    rows = []
    with mp.get_context('spawn').Pool(int(os.environ.get('PROCS', 6))) as p:
        for r in p.imap_unordered(one, keys):
            rows.append(r); print(len(rows), len(keys), r['outcome'], r['key'], r.get('why', ''), flush=True)
            name = re.sub(r'[^\w.]+', '_', r['key'].split('::')[1])[:80]
            L = [r['key'], f"outcome now: {r['outcome']}   state: {r.get('state')}   contract: {r.get('variant')}   inputs asked: {r.get('asked')}   differ: {r.get('differ')}", r.get('why', '')]
            for f in r.get('found', []):
                L += ['', f"--- {f['set']} input {f['input']}: {f['kind'] or 'no sanitizer report'}", 'C:    ' + f['c'], 'Rust: ' + f['rust'], '', f['report'], '', 'the input in words:', f['shown']]
            L += ['', '=== C ===', r.get('c', ''), '', '=== Rust (stored) ===', r.get('rust', '')]
            (out / (name + '.txt')).write_text('\n'.join(L))
    json.dump([{k: v for k, v in r.items() if k not in ('rust', 'c')} for r in sorted(rows, key=lambda r: r['key'])], open(out / 'look.json', 'w'), indent=1)
    import collections
    print(dict(collections.Counter(r['outcome'] for r in rows)))
