# SPDX-License-Identifier: GPL-2.0-only
"""Why exactly? A record of every result that was shown wrong and of every function that ended without a yes, with the
checker's full words and a model's account of the fault (owner, 27 and 29 December 2026: "the logs are really samey
and could have actual ai comment its exact issue"; "make sure its logged well with exact reason and elaborate with a
call if needed for ai to explain, the more details the better").

Two plain files in the state folder, one JSON object per line, only ever appended to:

    shown-wrong.jsonl   a stored result the checker later refused: key, rust (address in the store), stage, why (the
                        checker's full words with the failing input), at, written_by, checker (Anvil's version), and for
                        records filled in afterwards `outcome` (what a later checker says of that same Rust)
    explained.jsonl     key, rust, about ('shown wrong' | 'exhausted'), text, model, at

`anvil explain` asks a model once for every record that has no account yet. The model gets the C, the refused Rust and
the checker's words, and no tools. Its account is an opinion for the reader, never a verdict: nothing in Anvil acts on it."""
import json, time
from pathlib import Path
from . import context, translate

SYSTEM = 'You explain exactly why one Rust translation of a Linux kernel C function does not behave like the C. You are precise and brief.'
ASK = '''A checker ran this Rust translation and the original C on the same inputs and they differed. Say exactly why.

Answer in this form, plain text, at most 12 lines:
FAULT: one sentence naming the exact construct that is wrong (quote the Rust line or expression).
C DOES: what the C does at that place.
RUST DOES: what the Rust does instead, and on which inputs that shows.
FIX: the change that would make it right.
SURE: yes, or no with what you could not determine.
If the checker's words show that the C itself gave changing answers, or that the difference is in the test and not in the Rust, say that instead.

## The C function ({where})
```c
{c}
```

## The Rust that was refused
```rust
{rust}
```

## What the checker said ({stage})
{why}
'''


def read(path):
    p = Path(path)
    out = []
    for line in (p.read_text().splitlines() if p.exists() else []):
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def append(path, rec):
    with open(path, 'a') as f:
        f.write(json.dumps(rec, sort_keys=True) + '\n')


def shown_wrong(store, key, rust, stage, why, written_by=None, **more):
    """Record that the stored result `rust` (address) of `key` was refused. Never raises."""
    from . import VERSION
    try:
        append(store.root / 'shown-wrong.jsonl', dict(key=key, rust=rust, stage=stage, why=why or '', at=round(time.time()),
                                                      written_by=written_by or {}, checker=VERSION, **more))
    except OSError:
        pass


def pending(store):
    """[(about, key, rust address, stage, why)] that have no account yet."""
    done = {(e['key'], e['rust']) for e in read(store.root / 'explained.jsonl')}
    out = []
    for r in read(store.root / 'shown-wrong.jsonl'):
        if (r['key'], r['rust']) not in done and r.get('outcome', 'wrong') == 'wrong':
            done.add((r['key'], r['rust'])); out.append(('shown wrong', r['key'], r['rust'], r.get('stage', ''), r.get('why', '')))
    for it in store.select(state='exhausted', limit=10 ** 9):
        d = it['data']
        if d.get('cand') and (it['key'], d['cand']) not in done:
            out.append(('exhausted', it['key'], d['cand'], (d.get('history') or [{}])[-1].get('stage', ''), d.get('feedback', '')))
    return out


def run(store, corpus, fns, provider, model='sonnet', limit=None, work='/tmp', progress=None):
    """Ask for the missing accounts. Returns how many were written."""
    n = 0
    for about, key, rust, stage, why in pending(store)[:limit]:
        rec = fns.get(key)
        if rec is None:
            continue
        try:
            src = store.get(rust).decode()
        except Exception:
            continue
        c = context.original(corpus, rec) or ''
        prompt = ASK.format(where=f"{rec['file']}:{rec['line']}", c=c[:60000], rust=src[:60000], stage=stage, why=why[:6000])
        meta = dict(key=key, attempt=1, work=str(work), research=False, lookup=False, system=SYSTEM)
        try:
            text = provider.ask(prompt, model, meta)
        except Exception as e:      # a limit or a busy service: the rest waits for the next `anvil explain`
            if progress:
                progress(key, f'stopped: {type(e).__name__}: {e}'[:200])
            break
        append(store.root / 'explained.jsonl', dict(key=key, rust=rust, about=about, text=(text or '').strip()[:4000], model=meta.get('served_by') or model, at=round(time.time())))
        n += 1
        if progress:
            progress(key, (text or '').strip().split('\n')[0][:160])
    return n


def of(store, key):
    """Everything on record about `key`: (shown-wrong records, accounts)."""
    return ([r for r in read(store.root / 'shown-wrong.jsonl') if r['key'] == key], [e for e in read(store.root / 'explained.jsonl') if e['key'] == key])
