# SPDX-License-Identifier: GPL-2.0-only
"""An input contract says how to call a function legally: which integers are
free, which pointer is a string, which length governs which buffer.

Anvil does not trust any single guess. It proposes a few candidate contracts
from the signature and lets the original C, built with sanitizers, vote: the
contract under which the C runs cleanly on the most generated inputs wins.
A function for which no contract is clean enough is set aside, not guessed."""
import re

SIZE_NAME = re.compile(r'^(n|len|length|count|cnt|size|sz|bytes|nbytes|num|nr|maxlen|max|limit|nbits|bits|.*(_len|len|_size|size|_count|count|_bytes|_max|_nr))$', re.I)
MAXCAP = 256      # governed buffer bytes
MAXSTR = 200      # generated C string length
SLACK = 1024      # spare room behind a writable string


def supported(rec, layouts=None):
    """None if the harness can express this signature, else the reason. `layouts` (layout.params) describes record pointers."""
    layouts = layouts or {}
    if rec.get('variadic'):
        return 'variadic'
    r = rec['ret']
    if r['kind'] not in ('int', 'bool', 'void', 'ptr'):
        return 'returns ' + r.get('canon', r['kind'])
    if r['kind'] == 'ptr' and r.get('to') not in ('int', 'void') and not layouts:
        return 'returns pointer to ' + r.get('to', '?')
    for i, p in enumerate(rec['params']):
        if p['kind'] in ('int', 'bool'):
            continue
        if p['kind'] == 'ptr' and p.get('to') in ('int', 'void'):
            continue
        if isinstance(layouts.get(i), dict):
            continue
        if isinstance(layouts.get(i), str):
            return f"parameter {p['name']}: {layouts[i]}"
        return f"parameter {p['name']}: {p['c']}"
    if r['kind'] == 'ptr' and not any(p['kind'] == 'ptr' for p in rec['params']):
        return 'returns a pointer it did not receive'
    return None


def _base(rec):
    ret = {k: rec['ret'][k] for k in ('kind', 'bits', 'signed') if k in rec['ret']}
    return dict(name=rec['name'], ret=ret, params=[])


REC_VARIANTS = ('lists', 'kids', 'ring', 'self', 'null')
MAX_LISTS = 4     # list heads per record that may get entries
MAX_NODES = 3     # entries on one list


def _lists(lay):
    """Offsets of the `struct list_head`s inside a record: a next/prev pair whose pointers refer to list heads."""
    ptr = {l['off']: l for l in lay['leaves'] if l['kind'] == 'ptr'}
    out = []
    for off, l in sorted(ptr.items()):
        q = ptr.get(off + 8)
        if (q and l.get('rec') == q.get('rec') == 'list_head' and l.get('self') == q.get('self') == off
                and l['path'].rsplit('.', 1)[-1] == 'next' and q['path'].rsplit('.', 1)[-1] == 'prev'):
            out.append(off)
    return out[:MAX_LISTS]


def _rec_param(p, lay, variant, i, same):
    """Contract entry for a record pointer. Every pointer field gets a mode the driver can carry out."""
    d = dict(name=p['name'], role='rec', const=lay['const'], size=lay['size'], tname=lay['tname'], cname=lay['cname'], data=lay['data'],
             leaves=[l for l in lay['leaves'] if l['kind'] != 'ptr'], ptrs=[], opaque=bool(lay.get('opaque')))
    for l in lay['leaves']:
        if l['kind'] != 'ptr':
            continue
        s = dict(off=l['off'], path=l['path'], to=l['to'], mode='null')
        if variant != 'null' and 'self' in l:
            s.update(mode='self', at=l['self'])
            if variant == 'ring' and len(same) > 1:
                # records of one type handed in together form a ring in argument order: a well-formed list
                k = same.index(i)
                last = l['path'].rsplit('.', 1)[-1]
                if last in ('next', 'prev'):
                    s.update(mode='peer', peer=same[(k + (1 if last == 'next' else -1)) % len(same)])
        elif variant in ('lists', 'kids') and str(l['off']) in lay['kids']:
            s.update(mode='kid', kid=lay['kids'][str(l['off'])])
        d['ptrs'].append(s)
    if variant == 'lists':
        # Entries are bare list heads. A function that looks at the object around an entry leaves the entry's memory, the
        # sanitizer reports it, and that input does not count: then another variant wins the vote.
        d['lists'] = _lists(lay)
    return d


INPUTS = 3     # 2: buffers off alignment, lists with entries. 3: bit numbers outside a bitmap are seen (oracle.HOOK), index-sized
               # integers. Recorded in every contract, so that older oracles can be told apart.


def candidates(rec, layouts=None):
    """Ordered list of contracts to try."""
    return [dict(c, inputs=INPUTS) for c in _variants(rec, layouts)]


def narrowed(cs):
    """The same contracts for a function whose integers are bit numbers or indices: mostly 0 to 63. Only tried when the C
    cannot be called cleanly with integers from their whole range; the contract records it."""
    out = []
    for c in cs:
        ps = [dict(p, small=True) if p['role'] == 'int' and p['bits'] >= 16 and not p.get('governs') and not p.get('bool') else p for p in c.get('params') or []]
        if ps != (c.get('params') or []):
            out.append(dict(c, params=ps, variant=c['variant'] + '+small'))
    return out


LONG = 64      # elements behind a pointer to a number when nothing says how many there are (0.7.0)


def longer(cs):
    """The same contracts with LONG elements behind every pointer to a number that was taken for a single object
    (`int *res`, `u64 *out`). `u64 *data_source` can as well be a table the function fills from index 7 to 13: with one
    element every input wrote outside it and the function had "no input" (the owner's handoff of 31 December 2026,
    point 3: functions that reject the inputs). Tried only when the C cannot be called cleanly otherwise."""
    out = []
    for c in cs:
        ps = [dict(p, len=dict(fixed=LONG), long=True) if p.get('role') == 'buf' and p.get('len') == dict(fixed=1) else p for p in c.get('params') or []]
        if ps != (c.get('params') or []):
            out.append(dict(c, params=ps, variant=c['variant'] + '+long'))
    return out


def _variants(rec, layouts=None):
    layouts = {i: l for i, l in (layouts or {}).items() if isinstance(l, dict)}
    if layouts:
        plain = dict(rec, params=[p if i not in layouts else dict(p, kind='int', bits=64, signed=True) for i, p in enumerate(rec['params'])])
        base = _candidates(plain)[0]
        out, seen = [], []
        for v in REC_VARIANTS:
            if v == 'lists' and not any(_lists(l) for l in layouts.values()):
                continue
            c = dict(base, variant=base['variant'] + '+' + v, params=list(base['params']))
            for i, lay in layouts.items():
                same = [j for j, o in layouts.items() if o['tname'] == lay['tname'] and o['size'] == lay['size'] and not o.get('opaque')]
                c['params'][i] = _rec_param(rec['params'][i], lay, v, i, same)
            shape = [[(s['mode'], s.get('peer')) for s in p['ptrs']] + [p.get('lists', [])] for p in c['params'] if p['role'] == 'rec']
            if shape not in seen:
                seen.append(shape); out.append(c)
        return out
    return _candidates(rec)


def _candidates(rec):
    ps = rec['params']
    sizes = [i for i, p in enumerate(ps) if p['kind'] == 'int' and not p['signed'] and p['bits'] >= 32 and SIZE_NAME.match(p['name'])]
    ptrs = [i for i, p in enumerate(ps) if p['kind'] == 'ptr']
    if not sizes:  # an unnamed size: the only wide unsigned integer after a pointer
        late = [i for i, p in enumerate(ps) if p['kind'] == 'int' and not p['signed'] and p['bits'] == 64 and ptrs and i > ptrs[0]]
        if len(late) == 1:
            sizes = late

    def build(governed, label):
        c = _base(rec); c['variant'] = label
        claimed = {}
        if governed:
            prev = -1
            for s in sizes:
                for i in ptrs:
                    if prev < i < s and i not in claimed:
                        claimed[i] = s
                prev = s
        for i, p in enumerate(ps):
            if p['kind'] in ('int', 'bool'):
                c['params'].append(dict(name=p['name'], role='int', bits=p['bits'], signed=p['signed'], bool=p['kind'] == 'bool',
                                        governs=i in claimed.values()))
                continue
            elem = 1 if p['to'] == 'void' else p['bits'] // 8
            d = dict(name=p['name'], role='buf', const=p['const'], elem=elem, char=bool(p.get('char')) or p['to'] == 'void')
            if elem < 8:
                d['shift'] = elem     # the buffer may start at any multiple of its element size, not only where malloc puts it
            if i in claimed:
                d['len'] = dict(by=claimed[i])
            elif p.get('char'):
                d['len'] = 'cstr'
            else:
                d['len'] = dict(fixed=1)   # a single object: int *res, u64 *out
            c['params'].append(d)
        return c

    out = [build(True, 'governed')] if sizes and ptrs else []
    plain = build(False, 'strings')
    if not out or plain['params'] != out[0]['params']:
        out.append(plain)
    return out


# ---- Rust side of the ABI -------------------------------------------------
def rust_type(p):
    if p.get('role') == 'node':
        return '*const u8' if p['const'] else '*mut u8'      # the prompt gives byte offsets, not a Rust type of that name
    if p.get('role') == 'fn':
        return '*const u8'
    if p.get('role') == 'rec':
        return ('*const ' if p['const'] else '*mut ') + p['tname']
    if p.get('role') == 'buf':
        t = {1: 'u8', 2: 'u16', 4: 'u32', 8: 'u64'}[p['elem']]
        return ('*const ' if p['const'] else '*mut ') + t
    if p.get('bool'):
        return 'bool'
    return ('i' if p['signed'] else 'u') + str(p['bits'])


def rust_signature(c):
    args = ', '.join(f"{_ident(p['name'])}: {rust_type(p)}" for p in c['params'])
    r = c['ret']
    ret = '' if r['kind'] == 'void' else ' -> ' + ('bool' if r['kind'] == 'bool' else '*mut u8' if r['kind'] == 'ptr' else ('i' if r['signed'] else 'u') + str(r['bits']))
    # A kernel function named like a Rust keyword (`yield`) is written `r#yield`; the exported symbol is still `yield`.
    return f'#[no_mangle]\npub unsafe extern "C" fn {"r#" if c["name"] in RUST_KEYWORDS else ""}{c["name"]}({args}){ret}'


RUST_KEYWORDS = {'as', 'box', 'break', 'const', 'continue', 'crate', 'dyn', 'else', 'enum', 'extern', 'false', 'fn', 'for', 'if', 'impl', 'in',
                 'let', 'loop', 'match', 'mod', 'move', 'mut', 'pub', 'ref', 'return', 'self', 'static', 'struct', 'super', 'trait', 'true', 'type',
                 'unsafe', 'use', 'where', 'while', 'async', 'await', 'abstract', 'become', 'do', 'final', 'macro', 'override', 'priv', 'try',
                 'typeof', 'unsized', 'virtual', 'yield'}


def _ident(n):
    return n + '_' if n in RUST_KEYWORDS else n


ALIAS = {'usize': 'u64', 'isize': 'i64', 'c_int': 'i32', 'c_uint': 'u32', 'c_long': 'i64', 'c_ulong': 'u64', 'c_longlong': 'i64',
         'c_ulonglong': 'u64', 'c_short': 'i16', 'c_ushort': 'u16', 'c_char': 'u8', 'c_uchar': 'u8', 'c_schar': 'i8', 'size_t': 'u64',
         'c_void': 'u8', 'i8': 'i8'}


def _norm(t):
    t = re.sub(r'\b(?:core|std)::(?:ffi|os::raw)::', '', t.strip())
    t = re.sub(r'\s+', ' ', t)
    m = re.match(r'^\*\s*(const|mut)\s+(.+)$', t)
    if m:
        return '*'  # any pointee: only pointer-ness is ABI
    return ALIAS.get(t, t)


def abi_problem(c, rust_src):
    """Compare the exported function's Rust signature with the contract. Returns a message for the translator or None."""
    m = re.search(r'\bfn\s+(?:r#)?' + re.escape(c['name']) + r'\s*\(([^)]*)\)\s*(?:->\s*([^{]+?))?\s*(?:where\b[^{]*)?\{', rust_src, re.S)
    if not m:
        return f"the output must define `{c['name']}` exactly once as a function with a body"
    head = rust_src[max(0, m.start() - 200):m.start()]
    if 'extern "C"' not in head.split('}')[-1] + rust_src[m.start() - 30:m.start()] or 'no_mangle' not in head.split('}')[-1]:
        return f'`{c["name"]}` must be declared `#[no_mangle] pub unsafe extern "C" fn`'
    args = [a for a in re.split(r',(?![^<(]*[>)])', m.group(1)) if a.strip()]
    want = [rust_type(p) for p in c['params']]
    if len(args) != len(want):
        return f"`{c['name']}` must take {len(want)} parameters ({', '.join(want)}), found {len(args)}"
    for a, w, p in zip(args, want, c['params']):
        got = _norm(a.split(':', 1)[1]) if ':' in a else '?'
        if got != _norm(w) and not (w == 'bool' and got == 'bool'):
            return f"parameter `{p['name']}` must have type `{w}` (C ABI), found `{a.split(':', 1)[-1].strip()}`"
    r = c['ret']
    want_r = None if r['kind'] == 'void' else 'bool' if r['kind'] == 'bool' else '*' if r['kind'] == 'ptr' else ('i' if r['signed'] else 'u') + str(r['bits'])
    got_r = _norm(m.group(2)) if m.group(2) else None
    if got_r == '()':
        got_r = None
    if want_r != got_r:
        return f"`{c['name']}` must return `{want_r or '()'}`, found `{(m.group(2) or '()').strip()}`"
    return None
