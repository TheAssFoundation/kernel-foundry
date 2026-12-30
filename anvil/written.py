# SPDX-License-Identifier: GPL-2.0-only
"""An input in words, and back into bytes (A-WKIN2).

The checker's inputs are rows of bytes that only the driver can read. Here the same row is a list of named parts, in the
order worlddrv.py takes them: the integer arguments, the buffers, then for every object its fill byte, its named fields
and the pointers that may be NULL, the lists, and what the calls return. `parts` splits a row, `join` puts it together,
`edit` changes parts by name and `describe` prints them for a reader (a model, a person). Whoever writes an input this way
cannot write one of the wrong shape: a name that does not exist is refused, a value is cut to the width of its field, and
the C still decides whether it accepts the result.

Only for functions with a world (objects behind pointers); the others have a handful of integers and buffers.
Written with AI assistance (Claude)."""
import struct
from .contract import MAXCAP, MAXSTR
from .vectors import GN, end
from .world import TAPE


def _cap(c, p, ints):
    """Bytes of a buffer whose length an integer argument or the contract fixes."""
    ln = p['len']
    if 'by' in ln:
        q = c['params'][ln['by']]
        v = ints[ln['by']]
        v = v % (MAXCAP + 1) if q.get('governs') else v & 1 if q.get('bool') else v
        return v * p['elem']
    return ln['fixed'] * p['elem']


def parts(c, v):
    """[name, kind, bytes] for every part of the input v, in order; None if v is not an input of this contract.
    Kinds: int, text (a C string argument), bytes, null (1 = this pointer is NULL), fill, list, answer, and the helpers
    `alias` and `len` that belong to the buffer after them."""
    w = c.get('world')
    if not w:
        return None
    tail = b''
    if v.endswith(GN):
        n = len(w['nodes']) + len(c['params']) + 9
        v, tail = v[:-n], v[-n:]
    out, pos, ints = [], 0, {}

    def take(n, name, kind):
        nonlocal pos
        if pos + n > len(v):
            raise ValueError(name)
        out.append([name, kind, v[pos:pos + n]])
        pos += n
        return out[-1][2]
    try:
        for i, p in enumerate(c['params']):
            if p['role'] == 'int':
                ints[i] = int.from_bytes(take(8, 'arg ' + p['name'], 'int'), 'little')
        for i, p in enumerate(c['params']):
            if p['role'] != 'buf':
                continue
            take(1, f"arg {p['name']} (alias)", 'alias')
            own = int.from_bytes(take(2, f"arg {p['name']} (length)", 'len'), 'little')
            take(own % (MAXSTR + 1) if p['len'] == 'cstr' else _cap(c, p, ints), 'arg ' + p['name'], 'text' if p['len'] == 'cstr' else 'bytes')
        for n in w['nodes']:
            take(1, n['name'] + ' (every other byte)', 'fill')
            for h in n['hot']:
                name = n['name'] + ('.' + h['path'] if h['path'] else '')
                if h['kind'] == 'int':
                    take(h['bits'] // 8, name, 'int')
                elif h['kind'] == 'bits':
                    take(8 if h['width'] > 32 else 4, name, 'int')
                else:
                    take(h['size'], name, 'bytes')
            for p in n['ptrs']:
                if p['choice']:
                    take(1, n['name'] + '.' + p['path'], 'null')
        for n in w['nodes']:
            for k, _ in enumerate(n.get('lists', [])):
                take(1, f"{n['name']} (list {k}: 0 one entry, 1 empty, 2 two)", 'list')
        for k in range(TAPE):
            take(8, f'return {k}', 'answer')
    except ValueError:
        return None
    if pos != len(v):
        return None
    if tail:
        out.append(['(end piece)', 'end', tail])
    return out


def join(ps):
    return b''.join(p[2] for p in ps)


def _number(x):
    if isinstance(x, bool):
        return int(x)
    if isinstance(x, int):
        return x
    if isinstance(x, str):
        return int(x.strip().replace('_', ''), 0)
    raise ValueError(x)


def edit(c, v, sets):
    """The input v with the named parts changed; (bytes, names that were refused). A value is an integer (or "0x.."), a
    string for text, a list of byte values or a hex string for bytes, None or "NULL" for a pointer that may be NULL
    (anything else: it points to its object again). For `return K`, None or "NULL" makes a call that returns a pointer
    return none and "ERR 12" an error pointer; a call that returns a number reads the same part as that number. `arg NAME` set to None passes NULL for an object argument itself.
    A buffer whose length an integer argument governs is cut or filled with zeros to the new length."""
    ps = parts(c, v)
    if ps is None:
        return v, list(sets)
    by, bad, null_arg = {p[0]: p for p in ps}, [], None
    for name, val in sets.items():
        p = by.get(name)
        try:
            if p is None:
                args = [i for i, q in enumerate(c['params']) if q['role'] == 'node' and 'arg ' + q['name'] == name]
                if args and (val is None or val == 'NULL'):
                    null_arg = args[0]
                    continue
                raise ValueError(name)
            kind = p[1]
            if kind == 'answer' and (val is None or isinstance(val, str) and val.strip().upper().startswith(('NULL', 'ERR'))):
                # a call that returns a pointer reads the top byte (worlddrv.py, ans_ptr): no object, or an error pointer
                err = 0 if val is None or val.strip().upper().startswith('NULL') else max(1, min(133, abs(_number(val.strip()[3:].strip() or '12'))))
                # the driver takes the error number from the whole value above its lowest byte, modulo 133
                p[2] = ((0x7D << 56 | ((err - 1 - (0x7D << 48)) % 133) << 8) if err else 0x7E << 56).to_bytes(8, 'little')
            elif kind in ('int', 'answer', 'list', 'fill'):
                p[2] = (_number(val) & ((1 << 8 * len(p[2])) - 1)).to_bytes(len(p[2]), 'little')
            elif kind == 'null':
                p[2] = bytes([1 if val is None or val == 'NULL' or val == 0 else 0])
            elif kind == 'text':
                body = (val.encode('utf-8', 'replace') if isinstance(val, str) else bytes(val))[:MAXSTR].replace(b'\0', b'\1')
                p[2] = body
                by[name + ' (length)'][2] = struct.pack('<H', len(body))
            elif kind == 'bytes':
                body = bytes.fromhex(val) if isinstance(val, str) and all(ch in '0123456789abcdefABCDEF ' for ch in val) and val.strip() else val.encode('utf-8', 'replace') if isinstance(val, str) else bytes(x & 255 for x in val)
                p[2] = (body + bytes(len(p[2])))[:len(p[2])]
            else:
                raise ValueError(name)
        except (ValueError, TypeError, AttributeError):
            bad.append(name)
    # a buffer follows the integer that governs its length
    ints = {i: int.from_bytes(by['arg ' + q['name']][2], 'little') for i, q in enumerate(c['params']) if q['role'] == 'int'}
    for q in c['params']:
        if q['role'] == 'buf' and q['len'] != 'cstr':
            p = by['arg ' + q['name']]
            n = _cap(c, q, ints)
            p[2] = (p[2] + bytes(n))[:n]
    out = join([p for p in ps if p[1] != 'end'])
    tail = by.get('(end piece)')
    if null_arg is not None:
        out = end(c, out, null=null_arg)
    elif tail:
        out += tail[2]
    return out, bad


def describe(c, v, most=120):
    """The input as lines `name = value` that `edit` takes back. Fields that are zero are left out (and said so), long
    byte fields are cut; the names of all parts are in `names`."""
    ps = parts(c, v)
    if ps is None:
        return ''
    L, left = [], 0
    for name, kind, b in ps:
        if kind in ('alias', 'len', 'end'):
            continue
        if kind == 'null':
            if b[0]:
                L.append(f'{name} = NULL')
            continue
        if kind == 'text':
            L.append(f'{name} = {b.decode("latin-1")!r}')
            continue
        if kind == 'bytes':
            if any(b):
                L.append(f'{name} = hex {b[:24].hex()}' + (f' ... ({len(b)} bytes)' if len(b) > 24 else ''))
            else:
                left += 1
            continue
        x = int.from_bytes(b, 'little')
        if kind == 'answer' and x >> 56 in (0x7E, 0x7D):
            L.append(f'{name} = ' + ('NULL' if x >> 56 == 0x7E else f'ERR {1 + (x >> 8) % 133}') + f' (as a number: {hex(x)})')
            continue
        if kind == 'answer':
            x = x - (1 << 64) if x >> 63 and x >= (1 << 64) - 4096 else x
        if x or kind in ('answer', 'list') or name.startswith('arg '):
            L.append(f'{name} = {x if -4096 <= x < 4096 else hex(x)}')
        else:
            left += 1
    if len(L) > most:
        L = L[:most] + [f'... ({len(L) - most} more parts)']
    return '\n'.join(L) + (f'\n({left} more named fields are 0; pointers not listed lead to their objects)' if left else '')


def names(c, v):
    """Every name `edit` accepts for this input."""
    ps = parts(c, v) or []
    return [p[0] for p in ps if p[1] not in ('alias', 'len', 'end')] + ['arg ' + q['name'] for q in c['params'] if q['role'] == 'node']
