"""A-PARK1: why "the C driver did not answer every input". For each key: the stored oracle's test program is built
again as the checker builds it and run on both input files, several times; what is written down: how many answers
came, how it ended (exit code or signal), how long it took, what it said. Reads the store, writes nothing to it.
    python3 -B evidence/anvil-parked/diag.py KEY...
Written with AI assistance (Claude)."""
import sys, os, subprocess, tempfile, time, signal
from pathlib import Path
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'
from anvil import check, oracle as O, census, VERSION
from anvil.pipeline import load_config
from anvil.store import Store
OUT = Path('out/anvil'); cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
units = O.Units(corpus, OUT / 'objcache'); store = Store(OUT / 'state'); fns = {f['key']: f for f in census.load(corpus)}
print('anvil', VERSION)
for key in sys.argv[1:]:
    it = store.item(key); d = it['data'] or {}; rec = fns[key]
    print('==', key, '|', it['state'], '|', it.get('reason'))
    o = store.get_json(d['oracle']); c = o['contract']
    print('   contract:', c.get('variant'), '| inputs', len(o['tune']), len(o['held']), '| made by anvil', o.get('anvil') or o.get('version'), '| san', o.get('san'))
    with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
        T = Path(T)
        try:
            check.prepare(o, units, rec, T)
        except Exception as e:
            print('   prepare:', type(e).__name__, str(e)[:400]); continue
        for label in ('tune', 'held'):
            n = len(o[label]); exp = o[label + '_expected']
            for k in range(4):
                t0 = time.time()
                try:
                    r = subprocess.run([str(T / 'drv_c'), str(T / f'{label}.bin'), str(T / f'{label}.out')], capture_output=True, timeout=180)
                    code, err = r.returncode, (r.stderr or b'')[-300:].decode('utf8', 'replace')
                except subprocess.TimeoutExpired as e:
                    code, err = 'TIMEOUT 180 s', ''
                lines = (T / f'{label}.out').read_text().split('\n')[:-1] if (T / f'{label}.out').exists() else []
                how = code if not isinstance(code, int) or code >= 0 else 'signal ' + signal.Signals(-code).name
                print(f'   {label} run {k + 1}: answers {len(lines)} of {n} | ended: {how} | {time.time() - t0:.1f} s | {err.strip()[:200]!r}')
                if len(lines) != n and lines:
                    print('      last answer:', lines[-1][:120], '| the stored answer for the next input:', str(exp[len(lines)])[:120] if len(lines) < len(exp) else None)
