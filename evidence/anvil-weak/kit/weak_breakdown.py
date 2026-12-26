#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read-only counts from an Anvil state folder. Opens the database read-only; changes nothing. Checked against 0.5.1.

    python3 -B weak_breakdown.py [STATE_FOLDER] [CONFIG_JSON]

Defaults: out/anvil/state and out/anvil/config.json under the current folder (run it from the repository root), or
$ANVIL_OUT/$ANVIL_STATE. Prints:
  1. items per state (the dashboard's "set aside" is unsupported + exhausted + parked), and how many are one function counted twice
  2. the weak results by "rejected K of N", by header/own file, by file, by the extra inputs they already had, and over time
  3. verified results for which no damaged copy was tried at all
  4. who wrote the stored results
  5. how many exhausted items the next engine start will send out again"""
import collections, hashlib, json, os, posixpath, re, sqlite3, sys, time
from pathlib import Path

out = Path(os.environ.get('ANVIL_OUT', 'out/anvil'))
state = Path(sys.argv[1]) if len(sys.argv) > 1 else out / os.environ.get('ANVIL_STATE', 'state')
config = Path(sys.argv[2]) if len(sys.argv) > 2 else out / 'config.json'
db = sqlite3.connect(f'file:{state / "anvil.sqlite"}?mode=ro', uri=True)
rows = [(k, s, r, json.loads(d)) for k, s, r, d in db.execute('SELECT key,state,reason,data FROM items')]
when = dict(db.execute('SELECT key,updated FROM items'))
by = collections.defaultdict(list)
for row in rows:
    by[row[1]].append(row)
C = collections.Counter


def table(title, counter, top=12):
    print(f'\n{title}')
    for k, n in counter.most_common(top):
        print(f'  {n:>7}  {k}')
    if len(counter) > top:
        print(f'  {sum(counter.values()) - sum(n for _, n in counter.most_common(top)):>7}  (in {len(counter) - top} more rows)')


print(f'state folder: {state}   items: {len(rows)}')
table('1. items per state', C(s for _, s, _, _ in rows), top=30)
aside = sum(len(by[s]) for s in ('unsupported', 'exhausted', 'parked'))
print(f'  dashboard "set aside" = unsupported {len(by["unsupported"])} + exhausted {len(by["exhausted"])} + parked {len(by["parked"])} = {aside}')
print('  only the exhausted ones were ever shown to a model; unsupported ones stop at the oracle and cost no call')
norm = lambda k: posixpath.normpath(k.split('::')[0]) + '::' + k.split('::')[1]
for s in ('verified', 'weak'):
    twice = len(by[s]) - len({norm(k) for k, _, _, _ in by[s]})
    if twice:
        print(f'  {s}: {len(by[s])} records are {len(by[s]) - twice} different functions (a header reached by two paths, `a/../b.h`, is counted twice)')

weak = by['weak']
if weak:
    res = [d['result'] for _, _, _, d in weak]
    table(f'2a. weak ({len(weak)}): rejected K of N damaged copies', C(f"{r['killed']} of {r['mutants']}" for r in res), top=20)
    zero = sum(r['killed'] == 0 for r in res)
    print(f'  rejected none at all: {zero} ({100 * zero // len(weak)}%)')
    hdr = C('header (.h)' if k.split('::')[0].endswith('.h') else 'own (.c)' for k, _, _, _ in weak)
    table('2b. weak: where the function is defined', hdr)
    table('2c. weak: files with the most', C(k.split('::')[0] for k, _, _, _ in weak), top=15)
    print(f'\n2d. weak results by the extra inputs they already had, of {len(weak)}:')
    for name, field in (('boundary inputs around their own constants', 'extra'), ('other pointer shapes', 'shaped'), ('inputs from the fuzzer', 'fuzzed')):
        print(f'    {sum(r.get(field, 0) > 0 for r in res):>7}  {name}')
    print(f'    {sum(r.get("mutants", 0) == 0 for r in res):>7}  no damaged copy could be counted at all (0 of 0, more than 14 lines)')
    print(f'    {sum(r.get("unstable", 0) > 0 for r in res):>7}  the C took back some of its own answers')
    print(f'    median lines of Rust: weak {sorted(r["lines"] for r in res)[len(res) // 2]}'
          + (f', verified {sorted(d["result"]["lines"] for _, _, _, d in by["verified"])[len(by["verified"]) // 2]}' if by['verified'] else ''))

ver = by['verified']
if weak and ver:
    done = sorted(((when[k], s) for k, s, _, _ in ver + weak), reverse=True)
    print('\n2e. share of weak among results, by when they were stored (a recheck stores them again)')
    for n in (500, 1000, 2000, 5000, len(done)):
        if n <= len(done):
            part = done[:n]
            print(f'    newest {n:>6}: {sum(s == "weak" for _, s in part):>6} weak ({100 * sum(s == "weak" for _, s in part) / n:.0f}%)   since {time.strftime("%d %b %H:%M", time.localtime(part[-1][0]))}')
    days = collections.defaultdict(lambda: [0, 0])
    for t, s in done:
        days[time.strftime('%Y-%m-%d', time.localtime(t))][s == 'weak'] += 1
    for d in sorted(days)[-7:]:
        v, w = days[d]
        print(f'    {d}: {v:>6} verified, {w:>6} weak ({100 * w / max(1, v + w):.0f}%)')
if ver:
    none = sum(d['result']['mutants'] == 0 for _, _, _, d in ver)
    print(f'\n3. verified ({len(ver)}): accepted without any damaged copy tried (14 lines or fewer): {none} ({100 * none // len(ver)}%)')
    same = sum(d['result'].get('equivalent', 0) + d['result'].get('duplicate', 0) for _, _, _, d in ver)
    if same:
        print(f'   copies skipped because they were the same program: {same}')

stored = ver + weak
if stored:
    table('4a. who wrote the stored results (provider:model as recorded · served_by)',
          C(f"{d['result'].get('provider')}:{d['result'].get('model')} · {d['result'].get('served_by') or '-'}" for _, _, _, d in stored))
    table('4b. route number recorded with them', C(f"route {d['result'].get('route', 0)}" for _, _, _, d in stored))
    try:
        cfg = json.loads(config.read_text())
    except (OSError, ValueError):
        cfg = None
    if cfg and isinstance(cfg.get('routes'), list):
        n = len(cfg['routes'])
        gone = sum(d['result'].get('route', 0) >= n for _, _, _, d in stored)
        other = sum(d['result'].get('route', 0) < n and (cfg['routes'][d['result'].get('route', 0)].get('provider'), cfg['routes'][d['result'].get('route', 0)].get('model', ''))
                    != (d['result'].get('provider'), d['result'].get('model', '')) for _, _, _, d in stored)
        print(f'\n4c. against {config} ({n} route(s): ' + ', '.join(f"{r.get('provider')} {r.get('model', '')}".strip() for r in cfg['routes']) + ')')
        print(f'    results whose route number does not exist today: {gone}')
        print(f'    results whose route means another model today:   {other}   (since 0.2.1 a recheck keeps who wrote them)')
    else:
        print(f'\n4c. no readable routes in {config}: the built-in default applies (claude sonnet x4, then codex x3)')

ex = by['exhausted']
if ex:
    ids = C(d.get('routes_id') or '(none: sent back with retry)' for _, _, _, d in ex)
    table(f'5. exhausted ({len(ex)}) by the routes they are stamped with', ids)
    print('   at engine start every exhausted item that has not yet run out on today\'s routes+prompt goes to route 0 again')
    if cfg and isinstance(cfg.get('routes'), list) and Path('anvil/translate.py').exists():
        # today's stamp, computed the way pipeline.py does: sha256 of [routes, PROMPT_VERSION]
        version = int(re.search(r'^PROMPT_VERSION\s*=\s*(\d+)', Path('anvil/translate.py').read_text(), re.M).group(1))
        today = hashlib.sha256(json.dumps([cfg['routes'], version], sort_keys=True).encode()).hexdigest()[:12]
        again = sum(today not in (d.get('routes_id'), *d.get('ran_out', [])) and bool(d.get('oracle')) for _, _, _, d in ex)
        first = cfg['routes'][0]
        print(f'   today\'s stamp is {today}: the next engine start sends {again} of them to route 0 ({first.get("provider")} {first.get("model", "")})')
    else:
        print('   (today\'s stamp not computed: needs `routes` in the config file and the repository root as current folder)')
    table('   last failing stage', C(re.sub(r' · attempts:.*', '', r) for _, _, r, _ in ex))
for s in ('unsupported', 'parked'):
    if by[s]:
        b = C(re.sub(r'\d+', 'N', re.sub(r'(needs|ambiguous|two units define|reads or writes kernel state:|parameter|returns pointer to|signature: parameter)\s+.*', r'\1 …', r))[:80] for _, _, r, _ in by[s])
        table(f'{s} ({len(by[s])}): why', b, top=10)
