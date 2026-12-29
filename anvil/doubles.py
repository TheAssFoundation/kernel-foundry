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


def plan(store, corpus):
    """[(plain key, kept row, [rows to drop])] for every function whose stored keys are not exactly its plain key."""
    groups = {}
    for f in census.raw(corpus):
        groups.setdefault(census.plain_key(f['key']), set()).add(f['key'])
    out = []
    for key, olds in sorted(groups.items()):
        if olds == {key}:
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


def merge(store, corpus, now=None):
    """Do it. The caller holds the engine lock: no engine may work on the store meanwhile."""
    todo = plan(store, corpus)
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
