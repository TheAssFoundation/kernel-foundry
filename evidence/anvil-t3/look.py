#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""How a function behaves in its world, no model: look.py KEY... or look.py --sample N SEED TIER. Shows why inputs do not count."""
import collections, os, random, subprocess, sys, tempfile, time, traceback
from pathlib import Path
sys.path.insert(0, os.getcwd())
import anvil.oracle as O
from anvil import census
from anvil.engine import Unsupported
C = Path('out/anvil/corpus/lab'); U = O.Units(C, os.environ.get('OBJ', '/tmp/oc')); F = {f['key']: f for f in census.load(C)}
def vote(cands, cl, live, rec, units, work, text, key, sym):
    c = cands[0]; print('lists', [(n['name'], n['lists']) for n in c['world']['nodes'] if n.get('lists')][:4]) if any(n.get('lists') for n in c['world']['nodes']) else None; (work / 'd.c').write_text(O.generate(c, sym))
    for v, x in (('plain', []), ('san', ['-DSAN'])):
        ok, u, e = O.link(units, cl.objects(v), [*x, *O.linkflags(c), work / 'd.c', work / 'shim.c'], work / ('d_' + v), work, v)
        if not ok: print('LINK', key, v, e[:900]); return
    vs = O.vectors.make(c, text, key)[0][:200]; (work / 'v').write_bytes(O.vectors.pack(vs))
    a = O.run_driver(work / 'd_plain', work / 'v', work / 'o1', len(vs)); b = O.run_driver(work / 'd_san', work / 'v', work / 'o2', len(vs), env=O.SAN_ENV)
    cat = collections.Counter((x[:7] if x[0] == '!' else 'po' if 'ptr-out' in x else 'ok', y[:7] if y[0] == '!' else 'po' if 'ptr-out' in y else 'same' if x == y else 'DIFF') for x, y in zip(a, b))
    w = c['world']; print(key, dict(cat), '\n  nodes', [(n['name'], n['size'], len(n['hot']), [p['path'] for p in n['ptrs']]) for n in w['nodes']][:8], '\n  stubs', [s['name'] for s in w['stubs']][:20], 'consts', [x['sym'] for x in w['consts']][:6])
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y or 'ptr-out' in x or x[0] == '!':
            print('  P', x[:200]); print('  S', y[:200])
            r = subprocess.run([work / 'd_plain', work / 'v', 'x', str(i)], capture_output=True, text=True); print('  V', r.returncode, r.stdout[:int(os.environ.get('LONG', 700))].replace('\n', '\n    '))
            r = subprocess.run([work / 'd_san', work / 'v', 'x', str(i)], capture_output=True, text=True, env=dict(O.SAN_ENV, ASAN_OPTIONS=O.SAN_ENV['ASAN_OPTIONS'].replace('symbolize=0', 'symbolize=1')))
            print('  SAN', [l.strip()[:170] for l in r.stderr.splitlines() if 'ERROR' in l or 'runtime error' in l or l.strip().startswith('#')][:4]); break
    raise Unsupported('looked')
if __name__ == '__main__':
    O._vote = vote
    ks = sys.argv[1:]
    if ks[0] == '--sample':
        ks = random.Random(int(ks[2])).sample([k for k, f in F.items() if f['tier'] == ks[3]], int(ks[1]))
    for k in ks:
        rec, t = F[k], time.time()
        with tempfile.TemporaryDirectory() as w:
            try:
                O.build_world(rec, U, w, census.load_i(C, U.rows[rec['tu']]['i'])[rec['start']:rec['stop']].decode())
            except Unsupported as e:
                if str(e) != 'looked': print('UNS', k, str(e)[:300], '%.1fs' % (time.time() - t))
            except Exception: print('BUG', k, traceback.format_exc()[-900:])
