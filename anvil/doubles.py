# SPDX-License-Identifier: GPL-2.0-only
"""One function, one record (owner, 29 December 2026: "stop merge header functions from being stored twice ... only one
should exist").

The cause was in the census: it told functions apart by (file, name, line) with the file as the compiler spelled it, so
a header reached as `arch/x86/events/amd/../perf_event.h` was another file than `arch/x86/events/perf_event.h` and each
of its functions was stored again: 392 functions two or four times, 722 records too many, each translated and judged on
its own. The census now spells a file one way (census.single); this module brings a store written before that in line.

Of the records of one function the best one stays: verified before weak, before a result waiting to be judged, before
one a model is still asked for, before the rest; among equals the one under the plain spelling. It gets the plain key.
The others are written whole to state/doubles-merged.jsonl first and then removed; their events stay, under the plain
key. Which unit's record was kept is written to the corpus (doubles.json), so the census record that stands for the
function is the one its stored result was judged against. All of it is one transaction and may be run again."""
import json, os, time
from pathlib import Path
from . import census

RANK = ('verified', 'weak', 'check')


def _rank(row):
    s = row['state']
    return RANK.index(s) if s in RANK else 3 if s.startswith('translate') else 4 if s == 'exhausted' else 5


def plan(store, corpus, only=None):
    """[(plain key, kept row, [rows to drop])] for every function whose stored keys are not exactly its plain key."""
    groups = {}
    for f in census.raw(corpus):
        groups.setdefault(census.plain_key(f['key']), set()).add(f['key'])
    out = []
    for key, olds in sorted(groups.items()):
        if olds == {key} or (only is not None and key not in only):
            continue
        rows = [r for r in (store.item(k) for k in sorted(olds)) if r]
        if not rows or [r['key'] for r in rows] == [key]:
            continue
        rows.sort(key=lambda r: (_rank(r), r['key'] != key, r['key']))
        out.append((key, rows[0], rows[1:]))
    return out


def report(todo):
    from collections import Counter
    kept, dropped = Counter(r['state'] for _, r, _ in todo), Counter(d['state'] for _, _, ds in todo for d in ds)
    return dict(functions=len(todo), renamed_only=sum(1 for _, _, ds in todo if not ds), records_removed=sum(dropped.values()),
                kept=dict(kept), removed=dict(dropped),
                differing=[dict(key=k, kept=f"{r['key']} ({r['state']})", removed=[f"{d['key']} ({d['state']})" for d in ds])
                           for k, r, ds in todo if any(d['state'] != r['state'] for d in ds)])


def merge(store, corpus, now=None, only=None):
    """Do it. The caller holds the engine lock: no engine may work on the store meanwhile."""
    todo = plan(store, corpus, only)
    if not todo:
        return report(todo)
    now = time.time() if now is None else now
    choice = census.chosen(corpus)
    choice.update({key: row['key'] for key, row, _ in todo})
    p = Path(corpus) / 'doubles.json'
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(choice, indent=0, sort_keys=True)); os.replace(tmp, p)
    with open(store.root / 'doubles-merged.jsonl', 'a') as log:      # before anything is removed
        for key, row, drops in todo:
            for d in drops:
                log.write(json.dumps(dict(at=now, function=key, kept=row['key'], kept_state=row['state'], removed=d), sort_keys=True) + '\n')
        log.flush(); os.fsync(log.fileno())
    with store.lock, store.db:
        for key, row, drops in todo:
            for d in drops:
                store.db.execute('DELETE FROM items WHERE key=?', (d['key'],))
                store.db.execute('UPDATE events SET key=? WHERE key=?', (key, d['key']))
            if row['key'] != key:
                store.db.execute('UPDATE items SET key=? WHERE key=?', (key, row['key']))
                store.db.execute('UPDATE events SET key=? WHERE key=?', (key, row['key']))
            detail = f"kept {row['key']} ({row['state']})" + ''.join(f"; removed {d['key']} ({d['state']})" for d in drops)
            store.db.execute('INSERT INTO events(at,key,kind,detail) VALUES(?,?,?,?)', (now, key, 'doubles merged', detail[:500]))
    return report(todo)


def trial(state, corpus, scratch, n=12, seed=0):
    """The small batch tester (owner, 29 December 2026: "make a test to do it and see if it works"). Copies the store
    and the census to `scratch`, merges `n` really doubled functions there and nothing else, and says for each one
    what was stored before, what is stored after, and whether every claim holds. The real store is only read."""
    import random, shutil, sqlite3
    from .store import Store
    scratch = Path(scratch)
    (scratch / 'state').mkdir(parents=True); (scratch / 'corpus').mkdir()
    src = sqlite3.connect(f"file:{Path(state) / 'anvil.sqlite'}?mode=ro", uri=True)
    dst = sqlite3.connect(scratch / 'state' / 'anvil.sqlite'); src.backup(dst); dst.close(); src.close()
    shutil.copy(Path(corpus) / 'census.jsonl.zst', scratch / 'corpus')
    store, corpus = Store(scratch / 'state'), scratch / 'corpus'
    todo = plan(store, corpus)
    # a batch with every kind in it: four records, two records, unequal states, stored once under a dotted name
    kinds = {}
    for t in todo:
        kind = ('stored once, dotted name' if not t[2] else 'unequal states' if any(d['state'] != t[1]['state'] for d in t[2])
                else f'{len(t[2]) + 1} equal records')
        kinds.setdefault(kind, []).append(t)
    rng, batch = random.Random(seed), []
    while len(batch) < min(n, len(todo)):
        for kind in sorted(kinds):
            if kinds[kind] and len(batch) < n:
                batch.append(kinds[kind].pop(rng.randrange(len(kinds[kind]))))
    only = {key for key, _, _ in batch}
    before = {key: [row] + drops for key, row, drops in batch}
    others = {r[0]: r[1:] for r in store.db.execute('SELECT key,state,data FROM items')}
    total = len(others)
    merge(store, corpus, only=only)
    fns = {f['key']: f for f in census.load(corpus)}
    raw = {f['key']: f for f in census.raw(corpus)}
    log = [json.loads(l) for l in (store.root / 'doubles-merged.jsonl').read_text().splitlines()]
    out, bad = [], 0
    for key, rows in sorted(before.items()):
        kept, drops = rows[0], rows[1:]
        now = store.item(key)
        checks = {
            'one record, under the plain name': now is not None and all(store.item(r['key']) is None for r in rows if r['key'] != key),
            'it is the best one, unchanged': now is not None and (now['state'], now['data']) == (kept['state'], kept['data']),
            'no better record was dropped': all(_rank(d) >= _rank(kept) for d in drops),
            'the dropped ones are kept whole in the log': all(any(l['removed'] == d for l in log) for d in drops),
            'the census knows it by this name': key in fns and fns[key]['file'] == key.split('::')[0],
            "the census record is the kept result's unit": key in fns and fns[key]['tu'] == raw[kept['key']]['tu'],
        }
        bad += sum(not v for v in checks.values())
        out.append(dict(function=key, before=[f"{r['key']}  [{r['state']}]" for r in sorted(rows, key=lambda r: r['key'])],
                        after=f"{key}  [{now['state'] if now else 'MISSING'}]", kept=kept['key'], checks=checks))
    after = {r[0]: r[1:] for r in store.db.execute('SELECT key,state,data FROM items')}
    touched = {r['key'] for rows in before.values() for r in rows} | only
    untouched = all(after.get(k) == v for k, v in others.items() if k not in touched)
    removed = sum(len(rows) - 1 for rows in before.values())
    again = merge(store, corpus, only=only)['functions']
    summary = {'records before': total, 'records after': len(after), 'removed': removed, 'count is right': total - len(after) == removed,
               'every other record untouched': untouched, 'a second merge changes nothing': again == 0,
               'store file sound': store.db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'}
    bad += sum(v is False for v in summary.values())
    store.db.close()
    return dict(batch=out, summary=summary, failed_checks=bad)
