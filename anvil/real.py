# SPDX-License-Identifier: GPL-2.0-only
"""Inputs recorded in a booted kernel (A-REAL1, 0.6.6).

Some functions run cleanly on no input the generators make: they follow pointers through objects that only a running
kernel has put together. For those a recording stands in. The lab's kernel is booted under QEMU, and at a call of the
function the argument registers and the bytes of the objects of its contract are read (evidence/anvil-real/record.py).
Here those become inputs: `plan` says which bytes to read, `image` packs one recorded call for the test driver
(worlddrv.py, `im`), `save` and `load` keep them beside the store (out/anvil/real/), where the oracle looks when
nothing else worked (oracle.py, build_world).

What a recording is not: the kernel's memory. Only the objects the contract names are there. A pointer it does not name
keeps its kernel address, and the C stops on it if it follows it; a list with a recorded part is empty; what called functions of other files
return still comes from the input. A verdict on a `world+real` contract therefore rests on a few real states of the
function, each with many different answers of its callees, not on thousands of generated states.
"""
import hashlib, json, os
from pathlib import Path

REGISTERS = 6


def plan(c, rec):
    """What to read at a call of the function, or a string that says why it cannot be recorded."""
    w, ps = c['world'], c['params']
    odd = [p['name'] for p in ps if p.get('byvalue') or 'half' in p]
    if odd or len(ps) != len(rec['params']) or len(ps) > REGISTERS:
        return 'arguments are not one register each: ' + ', '.join(odd or ['their number'])
    return dict(name=rec['name'], params=[dict(name=p['name'], role=p['role'], node=p.get('node'), at=p.get('at', 0)) for p in ps],
                nodes=[dict(id=n['id'], name=n['name'], size=n['size'], sym=n.get('sym'),
                            ptrs=[dict(off=q['off'], to=q['to'], ref=q.get('at') if q['to'] == 'self' else q.get('ref')) for q in n['ptrs']]) for n in w['nodes']])


def image(p, hit):
    """One recorded call as the driver reads it: the integer arguments, then every object (see worlddrv.py)."""
    out = b''.join((hit['args'][i] & (1 << 64) - 1).to_bytes(8, 'little') for i, q in enumerate(p['params']) if q['role'] == 'int')
    img = hit.get('image') or {}
    for n in p['nodes']:
        got = img.get(str(n['id'])) or img.get(n['id'])
        if not got:
            out += b'\0'; continue
        addr, data = got[0], bytes.fromhex(got[1])
        if len(data) != n['size']:
            out += b'\0'; continue
        out += b'\1' + data
        for q in n['ptrs']:
            v = int.from_bytes(data[q['off']:q['off'] + 8], 'little')
            there = (img.get(str(q['ref'])) or img.get(q['ref'])) if q['to'] == 'node' else None
            out += bytes([1 if v == 0 else 2 if q['to'] == 'fn' or (q['to'] == 'self' and v == addr + q['ref']) or (there and there[0] == v) else 0])
    return out


def _path(out, key):
    h = hashlib.sha256(key.encode()).hexdigest()
    return Path(os.environ.get('ANVIL_REAL') or Path(out) / 'real') / h[:2] / (h + '.json')      # ANVIL_REAL: another folder (tests)


def save(out, key, p, hits):
    """Keep the recorded calls of one function (at most 8, the different ones)."""
    seen = {}
    for h in hits:
        seen.setdefault(image(p, h), dict(args=h['args'], image=h.get('image') or {}))
    path = _path(out, key); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(dict(key=key, plan=p, calls=list(seen.values())[:8])))
    tmp.replace(path)
    return len(seen)


def load(out, key):
    path = _path(out, key)
    try:
        return json.loads(path.read_text()) if path.exists() else None
    except (OSError, ValueError):
        return None


def images(c, got):
    """The recorded calls packed for contract c; none if the objects are no longer those that were recorded."""
    now = [(n['id'], n['size'], [(q['off'], q['to']) for q in n['ptrs']]) for n in c['world']['nodes']]
    then = [(n['id'], n['size'], [(q['off'], q['to']) for q in n['ptrs']]) for n in got['plan']['nodes']]
    roles = [(p['role'], p.get('node'), p.get('at', 0)) for p in c['params']] == [(p['role'], p['node'], p['at']) for p in got['plan']['params']]
    if now != then or not roles:
        return []
    return list(dict.fromkeys(image(got['plan'], h) for h in got['calls']))
