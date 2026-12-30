"""A-MEM1, second look: on the inputs where the Rust (built with rustc's AddressSanitizer) stops, what does the sanitized
C do today? Builds the C's own sanitized driver as the oracle does and asks the stored inputs again.
  same      = the sanitized C still gives the stored answer on that input: the C does not touch (or the sanitizer does
              not see it touch) what the Rust touched
  c_stops   = the sanitized C stops there too today: the input is outside the contract by today's rules (the stored
              oracle is older than the rule), no fault of the Rust
    cd <code copy with check-variant.patch, out -> the store> && python3 -B .../look_c.py KEYS.txt OUT.json
Written with AI assistance (Claude)."""
import sys, os, json, tempfile, re, multiprocessing as mp
from pathlib import Path
sys.path.insert(0, os.getcwd())
os.environ['RUSTC_BOOTSTRAP'] = '1'
from anvil import check, oracle as O, census
from anvil.oracle import run_driver, SAN_ENV, link, linkflags
from anvil.pipeline import load_config
from anvil.store import Store
OUT = Path('out/anvil'); G = {}


def one(key):
    if not G:
        cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
        G.update(units=O.Units(corpus, OUT / 'objcache'), store=Store(OUT / 'state'), fns={f['key']: f for f in census.load(corpus)})
    r = dict(key=key)
    try:
        it = G['store'].item(key); rec = G['fns'][key]; d = it['data']
        h = (d.get('result') or {}).get('rust') or d.get('cand')
        src = G['store'].get(h).decode(); o = G['store'].get_json(d['oracle'])
        with tempfile.TemporaryDirectory(dir=os.environ.get('ANVIL_SCRATCH') or '/tmp') as T:
            w = Path(T)
            check.prepare(o, G['units'], rec, w)
            o, _ = check.settle(o, w)
            cl = check._closure(o, G['units'], rec, w)
            ok, undef, err = link(G['units'], cl.objects('san'), ['-DSAN', *linkflags(o['contract']), w / 'drv.c', w / 'shim.c'], w / 'drv_san', w, 'san')
            if not ok:
                return dict(r, outcome='C not linked', why=err[-200:])
            exe, verdict, _ = check.build_candidate(o, G['units'], rec, src, w, 'ms', flags=['-Zsanitizer=address', '-g'], variant='san')
            if verdict is not None:
                return dict(r, outcome='Rust not built')
            n = bad_n = same = stops = other = 0; ex = []
            for name in ('tune', 'held'):
                exp = o[name + '_expected']
                got = run_driver(exe, w / f'{name}.bin', w / f'{name}.ms.out', len(exp), timeout=900, env=SAN_ENV)
                c = run_driver(w / 'drv_san', w / f'{name}.bin', w / f'{name}.san.out', len(exp), timeout=900, env=SAN_ENV)
                _, bad = check.compare(exp, got); n += len(exp); bad_n += len(bad)
                for i in bad:
                    if c[i] == exp[i]: same += 1
                    elif c[i].startswith('!'): stops += 1
                    else: other += 1
                    if len(ex) < 3: ex.append(dict(set=name, i=i, exp=exp[i][:80], c=c[i][:80], rust=got[i][:80]))
            r.update(asked=n, differ=bad_n, same=same, c_stops=stops, c_other=other, ex=ex, outcome='ok')
    except Exception as e:
        r.update(outcome='skipped', why=f'{type(e).__name__}: {e}'[:300])
    return r


if __name__ == '__main__':
    keys = [k for k in Path(sys.argv[1]).read_text().split('\n') if k]; rows = []
    with mp.get_context('spawn').Pool(int(os.environ.get('PROCS', 6))) as p:
        for r in p.imap_unordered(one, keys):
            rows.append(r); print(len(rows), len(keys), r['key'], r['outcome'], r.get('differ'), r.get('same'), r.get('c_stops'), r.get('c_other'), r.get('why', ''), flush=True)
    json.dump(sorted(rows, key=lambda r: r['key']), open(sys.argv[2], 'w'), indent=1)
