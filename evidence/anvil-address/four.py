# SPDX-License-Identifier: GPL-2.0-only
"""30 Dec 2026, A-ADDR1: the four real controls 0.6.4 accepted without an expected reason: every input that differs, asked alone
on both sides and of the moved C, word for word.  usage: four.py [NAME]  (repo root)"""
import json, sys, os, tempfile
from pathlib import Path
sys.dont_write_bytecode = True; sys.path.insert(0, '.')
from anvil import check, census, controls, oracle as O
from anvil.store import Store
OUT = Path('out/anvil'); store = Store(OUT / 'state'); units = O.Units(OUT / 'corpus/lab', OUT / 'objcache')
fns = {f['key']: f for f in census.load(OUT / 'corpus/lab')}
check.keep = lambda *a, **k: None
real = check.confirm
def spy(exe, vf, exp, got, bad, work, timeout=120, moved=None):
    kinds = {}
    for i in bad: kinds[got[i][:7] if got[i][0] == '!' else 'answer'] = kinds.get(got[i][:7] if got[i][0] == '!' else 'answer', 0) + 1
    e1, b1, k1 = real(exe, vf, exp, got, bad, work, timeout); e, b, k = real(exe, vf, exp, got, bad, work, timeout, moved)
    print('   ', Path(vf).name, 'differ', len(bad), kinds, '| after asking again', len(b1), 'C took back', k1, '| with the moved C', len(b), 'C took back', k)
    for i in [i for i in b1 if i not in b][:1]:
        print('      exp  ', exp[i][:300]); print('      moved', check.run_driver(moved(), vf, work / 'zz', len(exp))[i][:300]); print('      rust ', got[i][:300])
    return e, b, k
check.confirm = spy
want = ('n_tty_receive_char', '_perf_event_enable', 'sched_use_asym_prio', 'do_vmi_align_munmap')
for label, key, origin, rust, _ in controls.jobs(store):
    if key.split('::')[1] in want and (len(sys.argv) < 2 or key.endswith('::' + sys.argv[1])):
        for again in range(2):
            with tempfile.TemporaryDirectory(dir=os.environ['ANVIL_SCRATCH']) as T:
                w = Path(T) / 'w'; w.mkdir(); print('##', key, '|', origin)
                v = check.check(store.get_json(store.item(key)['data']['oracle']), units, fns[key], rust, w)
                print('   =>', v['verdict'], v['stage'], {k: x for k, x in (v.get('stats') or {}).items() if k in ('strong', 'unstable', 'tune', 'held', 'extra', 'across', 'fuzzed')})
