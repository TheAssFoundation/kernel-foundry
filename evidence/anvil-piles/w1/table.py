# SPDX-License-Identifier: GPL-2.0-only
"""W1: the trial of 30 as a table and a page. python3 -B evidence/anvil-piles/w1/table.py   Written with AI assistance (Claude)."""
import json, html, collections
from pathlib import Path
D = Path(__file__).resolve().parent
S = {r['key']: r for r in json.load(open(D / 'trial-30-short.json'))}
Lf = D / 'trial-30-long.json'; L = {r['key']: r for r in json.load(open(Lf))} if Lf.exists() else {}
hangs = [json.loads(l) for l in open(D / 'hangs-long.jsonl')] if (D / 'hangs-long.jsonl').exists() else []
def test(r): return None if r is None else ('why' not in r)
def cell(r):
    if r is None: return dict(t='not run yet')
    w = r.get('walk') or {}
    t = f"TEST {r['variant']}, {r['count']} of {r['inputs']} count, {r['distinct']} answers" if 'why' not in r else 'no test'
    ne = w.get('never_ended') or {}; ag = w.get('again') or {}
    return dict(t=t, places=f"{w['reached']} of {w['places']}" if 'places' in w else ('walk stopped: ' + w['stop'][:80] if w.get('stop') else 'no walk'),
                ended=w.get('ended', ''), walk_s=w.get('seconds', ''), runs=w.get('runs', ''),
                never=', '.join(f'{n} by {k}' for k, n in ne.items()) or ('0' if 'places' in w else ''),
                again=f"{ag.get('ended', 0)} of {ag.get('tried', 0)} ended ({ag.get('new_place', 0)} new place)" if ag.get('seconds') and 'places' in w else '', secs=r['secs'])
rows = []
for k in S:
    a, b = cell(S[k]), cell(L.get(k))
    rows.append((k.split('::')[1], a, b))
walked = [k for k in S if (S[k].get('walk') or {}).get('places')]
tx = []
tx.append(f"Trial of 30 (evidence/anvil-smatch/trial-keys-30.txt): the limits Anvil has had (walk 120 s) against the long pass (ANVIL_PATIENT=1: 1,800 s).")
tx.append(open(D / 'times.txt').read().strip()); tx.append('')
tx.append(f"get a test: short {sum(test(S[k]) for k in S)} of 30, long {sum(bool(test(L.get(k))) for k in S)} of {len(L)} run")
for name, who in (('short', S), ('long', L)):
    c = collections.Counter((who[k].get('walk') or {}).get('ended', 'no walk') for k in who if (who[k].get('walk') or {}).get('places'))
    ne = collections.Counter(); ag = collections.Counter()
    for k in who:
        w = who[k].get('walk') or {}
        ne.update(w.get('never_ended') or {}); ag.update({x: (w.get('again') or {}).get(x, 0) for x in ('tried', 'ended', 'new_place')})
    tx.append(f"{name}: what ended the walks: {dict(c)}; single runs that never ended, by rule: {dict(ne)}; second tries (60 s, 60 times the steps): {dict(ag)}")
    tx.append(f"{name}: seconds, all 30 together: {round(sum(who[k]['secs'] for k in who))}; the slowest: " + ', '.join(f"{k.split('::')[1]} {round(who[k]['secs'])}" for k in sorted(who, key=lambda k: -who[k]['secs'])[:5]))
tx.append(f"hangs (reached 1,800 s) in the long arm: {len(hangs)}: " + str(dict(collections.Counter(h['step'] for h in hangs)))); tx.append('')
for n, a, b in rows:
    if a.get('places', 'no walk') == 'no walk' and b.get('places', 'no walk') in ('no walk', None) and a['t'] == b.get('t'): continue
    tx.append(n)
    for lab, c in (('short', a), ('long ', b)):
        tx.append(f"   {lab}: {c['t']}" + (f" | walk {c['places']}, ended: {c['ended']}, {c['walk_s']} s, {c['runs']} runs, never ended: {c['never']}" + (f", second tries: {c['again']}" if c.get('again') else '') + f" | {c['secs']} s in all" if 'places' in c else ''))
    for h in hangs:
        if h['key'].endswith('::' + n): tx.append(f"   hang : {h['step']}, {h['took']} s, in hand: {h['holding'][:90]}")
(D / 'trial-30-table.txt').write_text('\n'.join(tx) + '\n'); print('\n'.join(tx))
