"""A-PARK1: which input loses its answer. Runs the stored oracle's C test program once on the held inputs, then each
input alone (the program's own single-input mode), and prints where the list of answers and the stored answers part.
    python3 -B evidence/anvil-parked/where.py KEY [tune|held]
Written with AI assistance (Claude)."""
import sys, os, subprocess, tempfile, signal
from pathlib import Path
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'
from anvil import check, oracle as O, census
from anvil.pipeline import load_config
from anvil.store import Store
OUT = Path('out/anvil'); cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
units = O.Units(corpus, OUT / 'objcache'); store = Store(OUT / 'state'); fns = {f['key']: f for f in census.load(corpus)}
key = sys.argv[1]; label = sys.argv[2] if len(sys.argv) > 2 else 'held'
it = store.item(key); o = store.get_json(it['data']['oracle']); rec = fns[key]
with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
    T = Path(T); check.prepare(o, units, rec, T)
    n = len(o[label]); exp = o[label + '_expected']
    subprocess.run([str(T / 'drv_c'), str(T / f'{label}.bin'), str(T / 'all.out')], capture_output=True, timeout=180)
    got = (T / 'all.out').read_text().split('\n')[:-1]
    print('answers', len(got), 'of', n)
    single = []
    for i in range(n):
        try:
            r = subprocess.run([str(T / 'drv_c'), str(T / f'{label}.bin'), str(T / 'x.out'), str(i)], capture_output=True, timeout=20)
            code = r.returncode; first = (r.stdout or b'').decode('utf8', 'replace').split('\n')[0][:70]
        except subprocess.TimeoutExpired:
            code, first = 'timeout', ''
        single.append((code, first))
    odd = [(i, c, f) for i, (c, f) in enumerate(single) if c != 0]
    print('inputs that do not end with 0 when run alone:', len(odd))
    for i, c, f in odd[:12]:
        print('   input', i, '| ended', c if not isinstance(c, int) or c >= 0 else 'signal ' + signal.Signals(-c).name, '| stored answer', str(exp[i])[:50], '| in the whole run at that place:', got[i][:50] if i < len(got) else None)
    # where the whole run parts from the stored answers (struck ones cannot be compared)
    k = next((i for i in range(min(len(got), n)) if exp[i] != '~' and got[i] != exp[i] and not (exp[i] == '!trap' and got[i] == '!bug')), None)
    print('first place where the whole run differs from the stored answers:', k, '|', (got[k][:60], str(exp[k])[:60]) if k is not None else '')
    print('last three answers of the whole run:', [g[:50] for g in got[-3:]], '| stored for the last three:', [str(e)[:50] for e in exp[-3:]])
