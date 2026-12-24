#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read-only look at an Anvil state folder before phase 3. Opens the database read-only; changes nothing.

    python3 -B weak_breakdown.py [STATE_FOLDER] [CONFIG_JSON]

Defaults: out/anvil/state and out/anvil/config.json under the current folder (run it from the repository root), or
$ANVIL_OUT/$ANVIL_STATE. Prints:
  1. items per state (the dashboard's "set aside" is unsupported + exhausted + parked)
  2. the weak results by "rejected K of N", by header/own file and by file
  3. verified results for which no damaged copy was tried at all
  4. who wrote the stored results, and results whose route number does not exist in today's config
  5. how many exhausted items the next engine start will send out again"""
import collections, hashlib, json, os, re, sqlite3, sys
from pathlib import Path

out = Path(os.environ.get('ANVIL_OUT', 'out/anvil'))
state = Path(sys.argv[1]) if len(sys.argv) > 1 else out / os.environ.get('ANVIL_STATE', 'state')
config = Path(sys.argv[2]) if len(sys.argv) > 2 else out / 'config.json'
db = sqlite3.connect(f'file:{state / "anvil.sqlite"}?mode=ro', uri=True)
rows = [(k, s, r, json.loads(d)) for k, s, r, d in db.execute('SELECT key,state,reason,data FROM items')]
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

weak = by['weak']
if weak:
    res = [d['result'] for _, _, _, d in weak]
    table(f'2a. weak ({len(weak)}): rejected K of N damaged copies', C(f"{r['killed']} of {r['mutants']}" for r in res), top=20)
    zero = sum(r['killed'] == 0 for r in res)
    print(f'  rejected none at all: {zero} ({100 * zero // len(weak)}%)')
    hdr = C('header (.h)' if k.split('::')[0].endswith('.h') else 'own (.c)' for k, _, _, _ in weak)
    table('2b. weak: where the function is defined', hdr)
    table('2c. weak: files with the most', C(k.split('::')[0] for k, _, _, _ in weak), top=15)
    print(f'\n2d. weak results that already got the 4,000 extra boundary inputs: {sum(r.get("extra", 0) > 0 for r in res)} of {len(weak)}')
    print(f'    median lines of Rust: weak {sorted(r["lines"] for r in res)[len(res) // 2]}'
          + (f', verified {sorted(d["result"]["lines"] for _, _, _, d in by["verified"])[len(by["verified"]) // 2]}' if by['verified'] else ''))

ver = by['verified']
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
        print(f'    results whose route number does not exist today: {gone}   (Anvil 0.2.0 `recheck` parks these as bug:IndexError)')
        print(f'    results whose route means another model today:   {other}   (Anvil 0.2.0 `recheck` relabels these to today\'s model)')
    else:
        print(f'\n4c. no readable routes in {config}: the built-in default applies (claude sonnet x4, then codex x3)')

ex = by['exhausted']
if ex:
    ids = C(d.get('routes_id') or '(none: sent back with retry)' for _, _, _, d in ex)
    table(f'5. exhausted ({len(ex)}) by the routes they are stamped with', ids)
    print('   at engine start every exhausted item whose stamp differs from today\'s routes+prompt goes to route 0 again')
    if cfg and isinstance(cfg.get('routes'), list) and Path('anvil/translate.py').exists():
        # today's stamp, computed the way pipeline.py does: sha256 of [routes, PROMPT_VERSION]
        version = int(re.search(r'^PROMPT_VERSION\s*=\s*(\d+)', Path('anvil/translate.py').read_text(), re.M).group(1))
        today = hashlib.sha256(json.dumps([cfg['routes'], version], sort_keys=True).encode()).hexdigest()[:12]
        again = sum(d.get('routes_id') != today and bool(d.get('oracle')) for _, _, _, d in ex)
        first = cfg['routes'][0]
        print(f'   today\'s stamp is {today}: the next engine start sends {again} of them to route 0 ({first.get("provider")} {first.get("model", "")})')
    else:
        print('   (today\'s stamp not computed: needs `routes` in the config file and the repository root as current folder)')
    table('   last failing stage', C(re.sub(r' · attempts:.*', '', r) for _, _, r, _ in ex))
for s in ('unsupported', 'parked'):
    if by[s]:
        b = C(re.sub(r'\d+', 'N', re.sub(r'(needs|ambiguous|two units define|reads or writes kernel state:|parameter|returns pointer to|signature: parameter)\s+.*', r'\1 …', r))[:80] for _, _, r, _ in by[s])
        table(f'{s} ({len(by[s])}): why', b, top=10)
