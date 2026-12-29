"""A-MEM1: verified translations run on their own inputs with memory-error detection on the Rust side (rustc's
AddressSanitizer; the C around it is the sanitized build, whose driver guards every object). Reads the store, changes
nothing. usage: mem_trial.py OUT.json [keys.json]"""
import sys, os, json, tempfile, time, re, subprocess, multiprocessing as mp
from pathlib import Path
os.environ['RUSTC_BOOTSTRAP'] = '1'
from anvil import check, oracle as O, census, controls
from anvil.oracle import run_driver, SAN_ENV
from anvil.pipeline import load_config
from anvil.store import Store
OUT = Path('out/anvil'); G = {}

def one(job):
    label, key, src = job
    if not G:
        cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
        G.update(units=O.Units(corpus, OUT / 'objcache'), store=Store(OUT / 'state'), fns={f['key']: f for f in census.load(corpus)})
    t = time.time(); r = dict(label=label, key=key)
    try:
        it = G['store'].item(key); rec = G['fns'][key]; o = G['store'].get_json(it['data']['oracle'])
        with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
            w = Path(T)
            check.prepare(o, G['units'], rec, w)
            o, _ = check.settle(o, w)
            exe, verdict, _ = check.build_candidate(o, G['units'], rec, src, w, 'ms', flags=['-Zsanitizer=address'], variant='san')
            if verdict is not None:
                return dict(r, outcome='not built', why=(verdict.get('stage') or '') + ': ' + (verdict.get('feedback') or '')[:300])
            found, asked = [], 0
            for name in ('tune', 'held'):
                exp = o[name + '_expected']
                got = run_driver(exe, w / f'{name}.bin', w / f'{name}.ms.out', len(exp), timeout=900, env=SAN_ENV)
                n, bad = check.compare(exp, got); asked += n
                for i in bad[:40]:
                    p = subprocess.run([str(exe), str(w / f'{name}.bin'), 'x', str(i)], capture_output=True, text=True, errors='replace', timeout=60, env=SAN_ENV)
                    m = re.search(r'ERROR: AddressSanitizer: ([\w-]+)[^\n]*\n(?:[^\n]*\n)?((?:READ|WRITE) of size \d+)?', p.stderr)
                    found.append(dict(set=name, input=i, c=exp[i][:80], rust=got[i][:80], asan=(m.group(1) + (' ' + m.group(2) if m.group(2) else '')) if m else None, alone=p.stderr[:200] if not m else ''))
                r.setdefault('differ', 0); r['differ'] += len(bad)
            kinds = sorted({f['asan'] for f in found if f['asan']})
            return dict(r, outcome='memory error' if kinds else 'differs without a report' if found else 'clean', kinds=kinds, asked=asked, found=found[:6], secs=round(time.time() - t, 1))
    except Exception as e:
        return dict(r, outcome='skipped', why=f'{type(e).__name__}: {e}'[:300])

if __name__ == '__main__':
    store = Store(OUT / 'state'); jobs = []
    acc = json.load(open('/home/gamer/Documents/kernel-foundry/evidence/anvil-controls/controls-across-2.json'))
    want = {r['label'] for r in acc['rows'] if r['label'].startswith('plant') and r['origin'] == 'one element further'}
    for label, key, kind, text, base in controls.jobs(store, 300):
        if label in want:
            jobs.append((label + ' · ' + next(r['outcome'] for r in acc['rows'] if r['label'] == label), key, text))
    if len(sys.argv) > 2 and sys.argv[2] == 'ALL':      # every stored result, whatever the re-judging run is doing with it just now
        jobs = []
        for state in ('verified', 'weak', 'check'):
            for it in store.select(state=state, limit=10 ** 9):
                d = it['data']; h = (d.get('result') or {}).get('rust') or (d.get('cand') if d.get('written_by') else None)
                if h and d.get('oracle'):
                    jobs.append(('stored', it['key'], store.get(h).decode()))
        jobs.sort(key=lambda j: j[1])
    for s in [] if len(sys.argv) > 2 and sys.argv[2] == 'ALL' else json.load(open(sys.argv[2] if len(sys.argv) > 2 else '/home/gamer/Documents/kernel-foundry/evidence/anvil-inputs/sample300.json')):
        it = store.item(s['key']); d = it['data'] if it else {}
        h = (d.get('result') or {}).get('rust') or (d.get('cand') if d.get('written_by') else None)
        if s.get('was') == 'verified' and h:
            jobs.append(('verified', s['key'], store.get(h).decode()))
    done = {}
    if os.environ.get('RESUME'):      # the progress lines of a pass a restart cut off: "N TOTAL outcome... stored KEY kinds"
        import re as _re
        for l in open(os.environ['RESUME'], errors='replace'):
            m = _re.match(r'\d+ \d+ (clean|memory error|differs without a report|not built|skipped) (?:stored|verified) (\S+)', l)
            if m:
                done[m.group(2)] = m.group(1)
        jobs = [j for j in jobs if j[1] not in done]
        print('resuming:', len(done), 'done before,', len(jobs), 'to do', file=sys.stderr, flush=True)
    if os.environ.get('ONLY'):
        jobs = jobs[:int(os.environ['ONLY'])]
    rows = []
    with mp.get_context('fork').Pool(int(os.environ.get('PROCS', 6)), maxtasksperchild=20) as p:
        for r in p.imap_unordered(one, jobs):
            if len(rows) % 500 == 499:      # a restart must not cost the details again
                json.dump(rows, open(sys.argv[1] + '.part', 'w'))
            rows.append(r); print(len(rows), len(jobs), r['outcome'], r['label'], r['key'], r.get('kinds') or r.get('why', '')[:120], file=sys.stderr, flush=True)
    import collections
    summary = {g: dict(collections.Counter(r['outcome'] for r in rows if (r['label'] in ('verified', 'stored')) == (g == 'verified'))) for g in ('verified', 'planted: one element further')}
    json.dump(dict(summary=summary, rows=sorted(rows, key=lambda r: (r['outcome'] == 'clean', r['label'], r['key']))), open(sys.argv[1], 'w'), indent=1)
    print(json.dumps(summary, indent=1))
