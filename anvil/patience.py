# SPDX-License-Identifier: GPL-2.0-only
"""The long pass (0.7.6, owner's handoff of 2 January 2027, part W1): one setting gives every limit on *the function's
own code running* thirty minutes, and whatever reaches that limit is a hang with a name, never a transient.

    ANVIL_PATIENT=1        1,800 s for the walk, the solver, the hunt and the test programs
    ANVIL_PATIENT=N        N seconds instead (trials)
    unset or 0             the limits Anvil has had (nothing changes)

Limits on tools (clang, rustc, nm, objcopy) never change: a compiler that takes thirty minutes is a fault, not a slow
function. The solver and the hunt are ended by counts before their clocks (instructions, runs): `factor` raises those
by the same share as the clock, or the clock alone would buy nothing.

A hang is written down where nothing loses it: OUT/state/hangs.jsonl, one line each (function, step, what was in hand,
Anvil version, date, the limit). `anvil report` shows the list as its own part. Written with AI assistance (Claude)."""
import json, os, time, contextvars
from pathlib import Path

ENV, LONG = 'ANVIL_PATIENT', 1800
STEPS = ('walk', 'solver', 'hunt', 'C test program', 'sanitized C', 'Rust test program')
_key = contextvars.ContextVar('anvil_patience_key', default='')


def seconds():
    """The long limit in force, or 0 when the pass is off."""
    v = os.environ.get(ENV, '').strip()
    if v in ('', '0'):
        return 0
    return LONG if v == '1' else max(1, int(v))


def limit(default):
    """A limit on the function's own code: the long one when the pass is on, never shorter than it was."""
    return max(default, seconds()) if seconds() else default


def factor(default):
    """By how much a count that ends a step before its clock grows, when the clock grows from `default` seconds."""
    return max(1, seconds() // default) if seconds() else 1


def about(key):
    """Which function the steps that follow belong to (oracle.build, check.check)."""
    _key.set(key or '')


def file(out=None):
    return Path(out or os.environ.get('ANVIL_OUT') or Path(__file__).resolve().parent.parent / 'out/anvil') / 'state' / 'hangs.jsonl'


def hang(step, holding, took=None, key=None, out=None):
    """Write one hang down; gives the words for a reason ("hangs in STEP"). Only what reached the long limit is one:
    with the pass off a step that ran out of time is what it always was."""
    from . import VERSION
    assert step in STEPS, step
    row = dict(key=key or _key.get() or '?', step=step, holding=str(holding)[:400], limit=seconds(), took=round(took) if took is not None else None,
               anvil=VERSION, at=time.strftime('%Y-%m-%d %H:%M:%S %z'))
    f = Path(os.environ['ANVIL_HANGS']) if os.environ.get('ANVIL_HANGS') else file(out)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        with open(f, 'a') as o:      # one short line, one write: whole or not there
            o.write(json.dumps(row) + '\n')
    except OSError:
        pass
    return f'hangs in the {step}' if not step[0].isupper() else f'hangs in the {step}'


def hangs(out=None):
    f = Path(os.environ['ANVIL_HANGS']) if os.environ.get('ANVIL_HANGS') else file(out)
    try:
        return [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    except OSError:
        return []
