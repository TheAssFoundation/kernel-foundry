# SPDX-License-Identifier: GPL-2.0-only
"""Memory layout of the records a function receives by pointer, taken from the
compiler (libclang), never guessed.

A record argument becomes a block of exactly sizeof(record) bytes. Its scalar
fields are data: generated as inputs and compared afterwards. Its pointer
fields are slots the harness fills according to a policy the original C votes
on (NULL, a pointer back into the record itself such as an empty list head, or
a separate small object). Padding is never compared."""
import re
from clang.cindex import CursorKind as K, TypeKind as T
from . import census, context

MAX_SIZE = 4096      # bytes of one record argument
MAX_LEAVES = 400
MAX_KIDS = 6
KID_BLOB = 64
KID_REC = 1024


def _name(t):
    s = re.sub(r'\b(const|volatile|struct|union|enum|restrict|__restrict)\b', ' ', t.spelling)
    s = re.sub(r'\s+', ' ', s).strip()
    return s if re.fullmatch(r'[A-Za-z_]\w*', s) else ''


def _walk(t, base, path, out, owners, depth=0):
    """Append leaves of type t located at bit offset `base`."""
    c = t.get_canonical()
    size = c.get_size()
    if len(out) > MAX_LEAVES or depth > 12 or size <= 0:
        if size > 0:
            out.append(dict(kind='raw', off=base // 8, size=size, path=path))
        return
    if c.kind == T.RECORD:
        decl = c.get_declaration()
        if decl.kind == K.UNION_DECL or base % 8:
            out.append(dict(kind='raw', off=base // 8, size=size, path=path))
            return
        owners = owners + [(c.spelling, base // 8)]
        for f in c.get_fields():
            off = base + f.get_field_offsetof()
            p = (path + '.' if path else '') + (f.spelling or '_')
            if f.is_bitfield():
                s = census.scalar(f.type)
                out.append(dict(kind='bits', bit=off, width=f.get_bitfield_width(), signed=bool(s and s[1]), path=p))
            else:
                _walk(f.type, off, p, out, owners, depth + 1)
        return
    if c.kind == T.CONSTANTARRAY:
        n, e = c.get_array_size(), c.element_type
        es = e.get_canonical().get_size()
        if n <= 0 or es <= 0:
            return
        if census.scalar(e) or n > 16:
            out.append(dict(kind='raw', off=base // 8, size=size, path=path, elem=es if census.scalar(e) else 0))
            return
        for i in range(n):
            _walk(e, base + i * es * 8, f'{path}[{i}]', out, owners, depth + 1)
        return
    if c.kind == T.POINTER:
        leaf = dict(kind='ptr', off=base // 8, path=path, **_pointee(c.get_pointee()))
        for name, at in reversed(owners):
            if leaf.get('rec') and name == leaf['rec_c']:
                leaf['self'] = at
                break
        out.append(leaf)
        return
    s = census.scalar(t)
    if s:
        out.append(dict(kind='int', off=base // 8, bits=s[0], signed=s[1], bool=c.kind == T.BOOL, path=path))
    else:
        out.append(dict(kind='raw', off=base // 8, size=size, path=path))


def _pointee(p):
    c = p.get_canonical()
    s = census.scalar(p)
    if s:
        return dict(to='int', bits=s[0], char=c.kind in (T.CHAR_U, T.CHAR_S, T.UCHAR, T.SCHAR))
    if c.kind == T.VOID:
        return dict(to='void')
    if c.kind == T.RECORD:
        return dict(to='record', rec=_name(c) or 'anon', rec_c=c.spelling, rsize=c.get_size())
    if c.kind in (T.FUNCTIONPROTO, T.FUNCTIONNOPROTO):
        return dict(to='fn')
    return dict(to='other')


def _ranges(leaves, size):
    """Merged [offset, length] byte ranges that hold data (everything except pointer slots and padding)."""
    marks = bytearray(size)
    for l in leaves:
        if l['kind'] == 'ptr':
            continue
        if l['kind'] == 'bits':
            a, b = l['bit'] // 8, (l['bit'] + l['width'] + 7) // 8
        elif l['kind'] == 'int':
            a, b = l['off'], l['off'] + l['bits'] // 8
        else:
            a, b = l['off'], l['off'] + l['size']
        for i in range(a, min(b, size)):
            marks[i] = 1
    out, i = [], 0
    while i < size:
        if marks[i]:
            j = i
            while j < size and marks[j]:
                j += 1
            out.append([i, j - i]); i = j
        else:
            i += 1
    return out


def _kid(leaf, pointee_type):
    """What a pointer field may point at when the harness gives it an object of its own."""
    if leaf['to'] == 'int':
        return dict(kind='str' if leaf.get('char') else 'blob', size=KID_BLOB, data=[[0, KID_BLOB]], selfs=[])
    if leaf['to'] == 'void':
        return dict(kind='blob', size=KID_BLOB, data=[[0, KID_BLOB]], selfs=[])
    if leaf['to'] == 'record' and 0 < leaf.get('rsize', -1) <= KID_REC:
        sub = []
        _walk(pointee_type, 0, '', sub, [])
        size = leaf['rsize']
        return dict(kind='rec', size=size, data=_ranges(sub, size), selfs=[[l['off'], l['self']] for l in sub if l['kind'] == 'ptr' and 'self' in l],
                    nulls=[l['off'] for l in sub if l['kind'] == 'ptr' and 'self' not in l])
    return None


def describe(ptype):
    """Layout of what one pointer parameter points at, or a string saying why it cannot be expressed."""
    p = ptype.get_canonical().get_pointee()
    c = p.get_canonical()
    const = p.is_const_qualified()
    leaves = []
    if c.kind == T.RECORD:
        size = c.get_size()
        if size <= 0:   # only ever passed on or compared: the C cannot look inside either
            return dict(size=16, const=const, tname='u8', cname=p.spelling, opaque=True, leaves=[dict(kind='raw', off=0, size=16, path='')],
                        data=[[0, 16]], kids={})
        if size > MAX_SIZE:
            return f'record of {size} bytes ({p.spelling})'
        _walk(p, 0, '', leaves, [])
        tname = _name(c) or 'u8'
    elif c.kind == T.POINTER:
        size = 8
        leaves.append(dict(kind='ptr', off=0, path='*', **_pointee(c.get_pointee())))
        inner = leaves[0]
        tname = '*mut ' + (inner['rec'] if inner['to'] == 'record' and inner['rec'] != 'anon' else 'u8')
    else:
        return 'pointer to ' + p.spelling
    if len(leaves) > MAX_LEAVES:
        return f'record with more than {MAX_LEAVES} fields ({p.spelling})'
    kids = {}
    # pointee types for the kids: walk the fields again alongside the leaves is costly; resolve lazily by path
    types = {}
    _types(p if c.kind == T.RECORD else None, '', types)
    if c.kind == T.POINTER:
        types['*'] = c.get_pointee()
    for l in leaves:
        if l['kind'] == 'ptr' and 'self' not in l and len(kids) < MAX_KIDS and l['path'] in types:
            k = _kid(l, types[l['path']])
            if k:
                kids[str(l['off'])] = k
    for l in leaves:
        l.pop('rec_c', None)
    return dict(size=size, const=const, tname=tname, cname=p.spelling, leaves=leaves, data=_ranges(leaves, size), kids=kids)


def _types(t, path, out, depth=0):
    """path -> pointee type for every pointer field reachable without following a pointer."""
    if t is None or depth > 12 or len(out) > MAX_LEAVES:
        return
    c = t.get_canonical()
    if c.kind == T.RECORD and c.get_declaration().kind != K.UNION_DECL:
        for f in c.get_fields():
            if not f.is_bitfield():
                _types(f.type, (path + '.' if path else '') + (f.spelling or '_'), out, depth + 1)
    elif c.kind == T.CONSTANTARRAY and 0 < c.get_array_size() <= 16 and not census.scalar(c.element_type):
        for i in range(c.get_array_size()):
            _types(c.element_type, f'{path}[{i}]', out, depth + 1)
    elif c.kind == T.POINTER:
        out[path] = c.get_pointee()


def needed(rec):
    return any(p['kind'] == 'ptr' and p.get('to') not in ('int', 'void') for p in rec['params'])


def params(corpus, row, rec):
    """{parameter index: layout dict or reason string} for every pointer parameter that is not a plain buffer."""
    src, tu = context._parse(corpus, row)
    target = None
    for cur in tu.cursor.get_children():
        if cur.kind == K.FUNCTION_DECL and cur.is_definition() and cur.spelling == rec['name'] and cur.extent.start.offset == rec['start']:
            target = cur
            break
    if target is None:
        raise LookupError('function not found in its unit: ' + rec['key'])
    out = {}
    for i, (p, a) in enumerate(zip(rec['params'], target.get_arguments())):
        if p['kind'] == 'ptr' and p.get('to') not in ('int', 'void'):
            if p.get('to') in ('fn', 'other'):
                out[i] = 'pointer to ' + ('a function' if p['to'] == 'fn' else a.type.spelling)
            else:
                out[i] = describe(a.type)
    return out
