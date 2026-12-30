"""A-MEM1: which half makes a stored Rust differ? The same Rust, built plainly and with rustc's sanitizer, linked with the
plain C and with the sanitized C, each asked the stored inputs twice.
    cd <code copy with check-variant.patch> && python3 -B .../look_mix.py KEY [KEY...]
Written with AI assistance (Claude)."""
import sys, os, tempfile
from pathlib import Path
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'
from anvil import check, oracle as O, census
from anvil.oracle import run_driver, SAN_ENV, link, linkflags
from anvil.pipeline import load_config
from anvil.store import Store
OUT = Path('out/anvil'); cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
units = O.Units(corpus, OUT / 'objcache'); store = Store(OUT / 'state'); fns = {f['key']: f for f in census.load(corpus)}
for key in sys.argv[1:]:
    it = store.item(key); rec = fns[key]; d = it['data']
    src = store.get((d.get('result') or {}).get('rust') or d.get('cand')).decode(); o = store.get_json(d['oracle'])
    with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
        w = Path(T); check.prepare(o, units, rec, w); o, _ = check.settle(o, w)
        cl = check._closure(o, units, rec, w)
        link(units, cl.objects('san'), ['-DSAN', *linkflags(o['contract']), w / 'drv.c', w / 'shim.c'], w / 'drv_san', w, 'san')
        exp = o['tune_expected']; T = int(os.environ.get('LIMIT', 900))
        print('=====', key, it['state'], o['contract'].get('variant'), 'inputs', len(exp), flush=True)
        c = run_driver(w / 'drv_san', w / 'tune.bin', w / 'c.out', len(exp), timeout=T, env=SAN_ENV)
        print('  sanitized C alone: differs from the stored answers on', sum(a != b for a, b in zip(c, exp) if b != '~'), flush=True)
        for tag, flags, variant in (('plain C + plain Rust', [], 'plain'), ('sanitized C + plain Rust', [], 'san'), ('sanitized C + sanitized Rust', ['-Zsanitizer=address'], 'san')):
            exe, v, _ = check.build_candidate(o, units, rec, src, w, 'x' + str(abs(hash(tag)) % 9999), flags=flags, variant=variant)
            if v is not None:
                print('  ', tag, 'not built'); continue
            for rep in (1, 2):
                got = run_driver(exe, w / 'tune.bin', w / 'r.out', len(exp), timeout=T, env=SAN_ENV)
                _, bad = check.compare(exp, got)
                print(f'  {tag}, run {rep}: differ {len(bad)}', [(i, exp[i][:40], got[i][:40]) for i in bad[:2]], flush=True)
