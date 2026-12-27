# SPDX-License-Identifier: GPL-2.0-only
"""The reference index: everything Anvil knows about every function, joined in one folder of plain files.

Made for models (and people) to look things up without searching the store: where a function is, what its arguments
point to, what it calls and who calls it, what became of it, and exactly what did not match. `anvil index` rebuilds it;
it only reads. Files (one JSON object per line unless said otherwise):

    README.md         what is here, when it was made, the counts, how to search it
    functions.jsonl   one line per function of the corpus
    pointers.jsonl    one line per pointer argument: its C type and the shape Anvil gives it in tests
    unmatched.jsonl   one line per function without a yes: the checker's last words (the input, the C's answer, the Rust's)
    reasons.tsv       the distinct reasons for set aside, exhausted and weak, most frequent first, with examples
    calls.jsonl       one line per function: what it calls and who calls it (by name, inside the corpus)
"""
import collections, json, re, time
from pathlib import Path


def _signature(rec):
    return f"{rec['ret'].get('c', '?')} {rec['name']}(" + ', '.join(f"{p.get('c', '?')} {p.get('name', '')}".strip() for p in rec.get('params', [])) + ')'


def kind_of(reason):
    """A reason with its names and numbers taken out, so that alike reasons can be counted together."""
    r = re.sub(r'`[^`]*`', '`…`', (reason or '').split(' · attempts:')[0])
    r = re.sub(r'(?<=: )[\w.$, *]+$', '…', r) if re.match(r'^(needs|calls|state it does not name|world does not link|sanitized build does not link|does not link)', r) else r
    r = re.sub(r'\b\d+(\.\d+)?\b', 'N', r)
    return r[:110]


def shape(p):
    """The test shape of one argument, in words a prompt uses."""
    role = p.get('role')
    if role == 'buf':
        return f"buffer, element {p.get('elem')} byte(s), length rule {p.get('len')}" + (', text' if p.get('char') else '') + (', read only' if p.get('const') else '')
    if role in ('rec', 'node'):
        return f"record {p.get('cname') or p.get('tname') or ''}".strip() + (' in a world of kernel objects' if role == 'node' else '')
    if role:
        return str(role) + (f" ({p.get('mode')})" if p.get('mode') else '')
    return ''


def build(store, fns, dest, version='', now=None):
    """Write the index for `store` (anvil.store.Store) and `fns` (census records by key) into the folder `dest`."""
    dest = Path(dest); dest.mkdir(parents=True, exist_ok=True)
    by_name = collections.defaultdict(list)
    for k, f in fns.items():
        by_name[f['name']].append(k)
    callers = collections.defaultdict(set)
    for k, f in fns.items():
        for c in f.get('calls', []):
            if c in by_name and c != f['name']:
                callers[c].add(f['name'])
    items = {it['key']: it for it in store.select(limit=10 ** 9)}
    states, reasons = collections.Counter(), collections.defaultdict(lambda: [0, []])
    n_ptr = n_un = 0
    with open(dest / 'functions.jsonl', 'w') as F, open(dest / 'pointers.jsonl', 'w') as P, open(dest / 'unmatched.jsonl', 'w') as U, \
            open(dest / 'calls.jsonl', 'w') as C:
        for key in sorted({*fns, *items}):
            f, it = fns.get(key), items.get(key)
            d = (it or {}).get('data') or {}
            state = it['state'] if it else 'not queued'
            states[state] += 1
            row = dict(key=key, state=state)
            if f:
                row.update(file=f['file'], line=f['line'], name=f['name'], signature=_signature(f), tier=f['tier'], tier_why=f.get('tier_why', []),
                           static=f.get('static'), unit=f.get('tu'), statements=f.get('stmts'), loops=f.get('loops'))
            if it and it.get('reason'):
                row['reason'] = it['reason']
            contract = None
            if d.get('oracle'):
                try:
                    o = store.get_json(d['oracle'])
                    contract = o['contract']
                    w = contract.get('world') or {}
                    row.update(test_shape=contract.get('variant'), inputs=(o.get('stats') or {}).get('tune_valid'), hidden_inputs=(o.get('stats') or {}).get('held_valid'),
                               may_call=[n for n in o.get('callable', []) if not o.get('live') or n in o['live']],
                               kernel_functions_replaced=[s['name'] for s in w.get('stubs', [])], kernel_data=[g['sym'] for g in w.get('globals', [])],
                               units_linked=o.get('units'))
                except Exception as e:      # a blob that cannot be read is said, not hidden
                    row['oracle_unreadable'] = f'{type(e).__name__}: {e}'[:120]
            r = d.get('result')
            if r:
                row.update(translated_by=r.get('model') or r.get('provider'), served_by=r.get('served_by'), rung=r.get('route'), attempts=r.get('attempts_total'),
                           damaged_copies=r.get('mutants'), damaged_copies_caught=r.get('killed'), copies_that_are_the_same_program=r.get('equivalent'),
                           rust_lines=r.get('lines'), rust_blob=r.get('rust'), can_panic=r.get('can_panic'))
            hist = d.get('history') or []
            if hist:
                row['refusals'] = [h.get('stage') for h in hist]
            if it:
                row['open_with'] = f'anvil/bin/anvil show {json.dumps(key)} --code'
            F.write(json.dumps(row, sort_keys=True) + '\n')
            if f:
                C.write(json.dumps(dict(key=key, name=f['name'], calls=f.get('calls', []), called_by=sorted(callers.get(f['name'], []))), sort_keys=True) + '\n')
                shapes = {p.get('name'): p for p in (contract or {}).get('params', [])}
                for p in f.get('params', []):
                    if p.get('kind') != 'ptr':
                        continue
                    n_ptr += 1
                    P.write(json.dumps(dict(key=key, state=state, argument=p.get('name'), c_type=p.get('c'), points_to=p.get('to'), record=p.get('record'),
                                            read_only=p.get('const'), test_shape=shape(shapes.get(p.get('name'), {})) or None), sort_keys=True) + '\n')
            if state in ('unsupported', 'exhausted', 'weak', 'parked') or state.startswith('translate:') and hist:
                n_un += 1
                said = d.get('feedback') or d.get('earlier') or ''
                U.write(json.dumps(dict(key=key, state=state, reason=(it or {}).get('reason', ''), refusals=[h.get('stage') for h in hist],
                                        checker_said=said[:6000], cut=len(said) > 6000), sort_keys=True) + '\n')
                if state in ('unsupported', 'exhausted', 'weak'):
                    g = reasons[(state, kind_of((it or {}).get('reason', '')))]
                    g[0] += 1
                    if len(g[1]) < 3:
                        g[1].append(key)
    with open(dest / 'reasons.tsv', 'w') as R:
        R.write('state\tcount\tkind of reason\texamples\n')
        for (state, kind), (n, ex) in sorted(reasons.items(), key=lambda x: (x[0][0], -x[1][0])):
            R.write(f'{state}\t{n}\t{kind}\t' + ' | '.join(ex) + '\n')
    when = time.strftime('%Y-%m-%d %H:%M', time.localtime(now or time.time()))
    lines = [f'# Anvil reference index', '', f'Made {when} by `anvil index` (Anvil {version}). It is a copy of the state at that minute; make it again after a run.', '',
             '| File | One line per | Count |', '|---|---|---:|',
             f'| `functions.jsonl` | function of the corpus: where it is, signature, state, reason, test shape, who translated it, refusals | {sum(states.values())} |',
             f'| `pointers.jsonl` | pointer argument: C type, what it points to, the shape Anvil gives it in tests | {n_ptr} |',
             f'| `unmatched.jsonl` | function without a yes: the checker\'s last words (input, the C\'s answer, the Rust\'s answer) | {n_un} |',
             f'| `reasons.tsv` | kind of reason for set aside, exhausted, weak (tab separated, most frequent first) | {len(reasons)} |',
             f'| `calls.jsonl` | function: what it calls, who calls it | {len(fns)} |', '',
             '## States', '', '| State | Functions |', '|---|---:|', *[f'| {s} | {n} |' for s, n in sorted(states.items(), key=lambda x: -x[1])], '',
             '`unsupported` is "set aside". `not queued` is in the census but was never given to Anvil. Records, not distinct functions: see README.md of the project.', '',
             '## Looking things up', '', '```sh',
             "rg -F '\"name\": \"vfs_statx\"' functions.jsonl                 # one function, everything about it",
             "rg -F '\"record\": \"struct file\"' pointers.jsonl | head       # every argument that points to a struct file",
             "rg -F 'vfs_fstatat' calls.jsonl | head                          # who calls it, what it calls",
             "rg -F '\"state\": \"exhausted\"' unmatched.jsonl                 # what the checker said to the ones every rung failed",
             "column -t -s $'\\t' reasons.tsv | head -30                      # why functions are set aside, by kind",
             'anvil/bin/anvil show KEY --code                                # the Rust, the history, the last refusal of one function',
             '```', '']
    (dest / 'README.md').write_text('\n'.join(lines))
    return dict(functions=sum(states.values()), pointers=n_ptr, unmatched=n_un, reason_kinds=len(reasons), states=dict(states), to=str(dest))
