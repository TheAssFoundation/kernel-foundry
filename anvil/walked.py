# SPDX-License-Identifier: GPL-2.0-only
"""Inputs from walking the C (0.7.4, the owner's line walker; anvil/walker/, first tried in evidence/anvil-walk/).

The C runs on nothing, one first touch of a page at a time, and the log says what each line read, wrote, compared and
called, and where each pointer went. Whatever a line looked at is then set to something else until every place has run
(anvil/walker/push.py). The report of those runs becomes a contract (object sizes, pointers inside objects, addresses of
kernel variables that are the same in every build, user memory an input can make fault, CPU registers set before the
call) and a generator of inputs (anvil/walker/feed.py).

A hint, never the truth: the walker only finds inputs. They count only where the plain and the sanitized C accept them
(oracle._vote, unchanged), the C stays the only judge, and this tier is tried last, when every other one gave no input:
nothing Anvil already tries is dropped or narrowed. ANVIL_WALK=0 switches it off; ANVIL_WALK_SECONDS is the walk's time
limit. Written with AI assistance (Claude)."""
import json, os, sys
from pathlib import Path
from .proc import run
from . import patience

HOME = Path(__file__).resolve().parent / 'walker'
SECONDS = 120      # one walk; a batch ends at the limit (push.py), then the report is made from what ran


class Stop(Exception):
    """The walk could not be made; the words say why (kept in the refusal)."""


def on():
    return os.environ.get('ANVIL_WALK', '1') != '0' and (HOME / 'push.py').exists()


def inputs(base, units, rec, work, seconds=None):
    """(contract, (inputs for the test, inputs held back), facts of the walk) for the function `rec`, from the contract
    `base` Anvil made itself (its signature, stand-ins and variables). Raises Stop with the reason."""
    seconds = int(seconds or os.environ.get('ANVIL_WALK_SECONDS') or patience.limit(SECONDS))
    out = Path(work) / 'walk'; out.mkdir(parents=True, exist_ok=True)
    (out / 'cands.json').write_text(json.dumps([dict(base, variant='world')]))
    env = dict(os.environ, WALK_KEY=rec['key'], WALK_CORPUS=str(units.corpus), WALK_OBJ=str(units.cache), WALK_OUT=str(out),
               WALK_SECONDS=str(seconds), WALK_PROCS=os.environ.get('ANVIL_WALK_PROCS', '2'), PYTHONDONTWRITEBYTECODE='1',
               WALK_AGAIN=os.environ.get('ANVIL_WALK_AGAIN', '60' if patience.seconds() else '0'))
    for step, limit in (('push.py', seconds * (3 if patience.seconds() else 2) + 240), ('export.py', 240)):
        r = run([sys.executable, '-B', HOME / step], timeout=limit, cwd=HOME, env=env, tool='walker')
        if not r.ok:
            lines = [l for l in r.err.strip().splitlines() if l.strip()]
            raise Stop(f'{step} ' + ('ran out of time' if r.timed_out else 'stopped: ' + (lines[-1][:160] if lines else f'exit {r.code}')))
    try:
        d = json.loads((out / 'walked.json').read_text())
    except (OSError, ValueError) as e:
        raise Stop(f'no result: {e}')
    if patience.seconds() and d['walk'].get('ended') == 'the clock' and d['walk'].get('seconds', 0) >= patience.seconds():
        patience.hang('walk', ' | '.join(d['walk'].get('in_hand') or []), d['walk'].get('seconds'), key=rec['key'])      # written down; what it found still counts
    c = dict(d['contract'], variant='world+walked')
    c['walked'] = dict(c.get('walked') or {}, places=d['walk']['places'], reached=d['walk']['reached'])
    return c, ([bytes.fromhex(v) for v in d['tune']], [bytes.fromhex(v) for v in d['held']]), d['walk']
