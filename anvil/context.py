# SPDX-License-Identifier: GPL-2.0-only
"""Everything a translator needs to read one function, and nothing else.

The unit handed over is always a complete function: the original source as
the developer wrote it (macros and comments intact), the same function as the
compiler saw it after preprocessing, and the complete text of every
declaration it refers to. Static helpers it calls are included whole. Nothing
is ever cut in the middle of a function."""
import json, re, tarfile, threading
from pathlib import Path
from compression import zstd
import clang.cindex as ci
from clang.cindex import CursorKind as K
from . import census

# 0.6.0 (owner, 28 December 2026: "bombard it till almost cutoff context window"): three to five times what 0.5 showed.
# A declaration that is left out is a thing the translator has to guess; the folder (translate.dossier) has all of them.
BUDGET = 160_000     # characters of declarations
HELPERS = 120_000    # characters of helper functions: counted apart, or one huge struct hides what the code calls
BIG_DECL = 40_000    # a single declaration larger than this is summarised by its first line
EVERYTHING = 10 ** 9
HELPER_DEPTH = 9     # helpers of helpers shown whole, this many calls deep (6 until 0.6.7: a system call's two wrappers and a guard's
                     # constructor used up five, and `__rcu_read_lock`, the one line that raises the preempt count, was a bare prototype)
CLEANUP = re.compile(rb'\b_{0,2}cleanup_{0,2}\s*\(\s*([A-Za-z_]\w*)\s*\)')      # __attribute__((__cleanup__(fn)))


def build_srcpack(corpus, tarball):
    """Keep the original text of every file in which the census found a function."""
    want = {f['file'] for f in census.load(corpus)}
    pack = {}
    with tarfile.open(tarball, 'r:xz') as tar:
        for m in tar:
            name = m.name.split('/', 1)[-1]
            if m.isfile() and name in want:
                pack[name] = tar.extractfile(m).read().decode('utf8', 'replace')
    (Path(corpus) / 'src.json.zst').write_bytes(zstd.compress(json.dumps(pack).encode(), level=9))
    return len(pack), len(want)


_pack, _pack_lock = {}, threading.Lock()


def original(corpus, rec):
    """The function as written, with the comment block directly above it."""
    with _pack_lock:
        if str(corpus) not in _pack:
            p = Path(corpus) / 'src.json.zst'
            _pack[str(corpus)] = json.loads(zstd.decompress(p.read_bytes())) if p.exists() else {}
    text = _pack[str(corpus)].get(rec['file'])
    if text is None:
        return ''
    lines = text.split('\n')
    a, b = rec['line'] - 1, rec['end']
    if not (0 <= a < b <= len(lines)):
        return ''
    # the declaration may start a line or two above the location clang reports (return type on its own line)
    while a > 0 and lines[a - 1].strip() and not lines[a - 1].strip().endswith((';', '}', '*/')) and not lines[a - 1].startswith('#'):
        a -= 1
    top = a
    if top > 0 and lines[top - 1].strip().endswith('*/'):
        k = top - 1
        while k > 0 and '/*' not in lines[k]:
            k -= 1
        if top - k < 80:
            top = k
    return '\n'.join(lines[top:b])


_tu_cache, _tu_lock = {}, threading.Lock()


def _parse(corpus, row):
    with _tu_lock:
        if row['i'] in _tu_cache:
            return _tu_cache[row['i']]
    src = census.load_i(corpus, row['i'])
    tu = ci.Index.create().parse('unit.i', args=['-x', 'cpp-output', *census.parse_flags(row['flags']), '-Wno-everything'],
                                 unsaved_files=[('unit.i', src.decode('utf8', 'surrogateescape'))])
    with _tu_lock:
        if len(_tu_cache) >= 3:
            _tu_cache.pop(next(iter(_tu_cache)))
        _tu_cache[row['i']] = (src, tu)
    return src, tu


def _text(src, cur):
    e = cur.extent
    return src[e.start.offset:e.end.offset].decode('utf8', 'replace')


def _squash(t):
    return re.sub(r'\n\s*\n+', '\n', re.sub(r'[ \t]+', ' ', t)).strip()


def gather(corpus, row, rec, budget=None, helpers_budget=None, big=None):
    """Return dict(pre, deps, helpers, externs, fields, omitted) for the function described by rec. The three limits
    default to the module's; EVERYTHING for each gives every declaration whole."""
    src, tu = _parse(corpus, row)
    target = None
    for cur in tu.cursor.get_children():
        if cur.kind == K.FUNCTION_DECL and cur.is_definition() and cur.spelling == rec['name'] and cur.extent.start.offset == rec['start']:
            target = cur
            break
    if target is None:
        raise LookupError('function not found in its unit: ' + rec['key'])
    order, seen, helpers, externs = [], set(), [], []
    by_name = {}

    def functions():
        if not by_name:
            for c in tu.cursor.get_children():
                if c.kind == K.FUNCTION_DECL and (c.is_definition() or c.spelling not in by_name):
                    by_name[c.spelling] = c
        return by_name
    big = BIG_DECL if big is None else big
    budget, bodies = [BUDGET if budget is None else budget], [HELPERS if helpers_budget is None else helpers_budget]
    fields = {}                 # 'struct x' -> {member: (byte, bit or None)}: every member the code names, laid out by the compiler
    used, cut = {}, set()       # enum constants the code names, by enum; declarations that did not fit

    def add(decl, depth):
        if decl is None or decl.kind == K.TRANSLATION_UNIT:
            return
        if decl.kind == K.ENUM_CONSTANT_DECL:
            used.setdefault(decl.semantic_parent.extent.start.offset, {})[decl.spelling] = decl.enum_value
            decl = decl.semantic_parent
        if decl.kind in (K.FIELD_DECL, K.PARM_DECL):
            return
        if decl.semantic_parent is None or decl.semantic_parent.kind != K.TRANSLATION_UNIT:
            return
        if decl.kind == K.FUNCTION_DECL:
            d = decl.get_definition()
            name = decl.spelling
            if name.startswith('__builtin_') or name == rec['name']:
                return
            if d is not None and (d.storage_class == ci.StorageClass.STATIC or 'inline' in _text(src, d)[:160].split('(')[0]):
                key = ('fn', d.extent.start.offset)
                if key in seen:
                    return
                seen.add(key)
                body = _text(src, d)
                if len(body) <= bodies[0] and depth < HELPER_DEPTH:
                    bodies[0] -= len(body)
                    walk(d, depth + 1)           # what the helper needs comes first
                    order.append((d.extent.start.offset, body)); helpers.append(name)
                    return
            key = ('proto', name)
            if key in seen:
                return
            seen.add(key)
            proto = _text(src, decl).split('{')[0].strip().rstrip(';') + ';'
            order.append((decl.extent.start.offset, _squash(proto))); externs.append(name)
            return
        if decl.kind in (K.STRUCT_DECL, K.UNION_DECL, K.ENUM_DECL, K.TYPEDEF_DECL, K.VAR_DECL):
            d = decl.get_definition() or decl
            key = ('decl', d.extent.start.offset)
            if key in seen:
                return
            seen.add(key)
            body = _text(src, d)
            if len(body) > big or len(body) > budget[0]:
                body = body.split('\n')[0][:300] + ' /* ... definition omitted: too large ... */'
                cut.add(d.extent.start.offset)
            else:
                if depth < 3:
                    walk(d, depth + 1)
            budget[0] -= len(body)
            order.append((d.extent.start.offset, body.rstrip().rstrip(';') + ';'))

    def place(expr):
        base = next(iter(expr.get_children()), None)
        t = base.type.get_canonical() if base is not None else None
        if t is not None and t.kind == ci.TypeKind.POINTER:
            t = t.get_pointee().get_canonical()
        if t is None or t.kind != ci.TypeKind.RECORD or not expr.spelling:
            return
        bits = t.get_offset(expr.spelling)
        if bits >= 0:
            name = re.sub(r'^(const |volatile )+', '', t.spelling)
            fields.setdefault(re.sub(r' at /k/[^)]*', '', name), {})[expr.spelling] = (bits // 8, bits % 8 or None)

    def walk(cur, depth):
        # A function named only in `__attribute__((cleanup(fn)))` is called when the variable leaves its scope: guard(),
        # scoped_guard(), __free(), CLASS(). The tree has no reference for it, so until 0.6.7 its body was never shown:
        # the translator saw `class_preempt_constructor` whole and had to guess what the destructor does. It is
        # preempt_enable(): lower the count and call the scheduler at zero. 21 of the 61 accounts of wrong translations
        # of the 0.6.3 run name it (evidence/anvil-address/accounts-0.6.3-run.txt, evidence/anvil-facts/results.txt).
        body = src[cur.extent.start.offset:cur.extent.end.offset]
        if b'cleanup' in body and CLEANUP is not None:
            for name in dict.fromkeys(CLEANUP.findall(body)):
                d = functions().get(name.decode())
                if d is not None and d != cur:
                    add(d, depth)
        for c in cur.walk_preorder():
            if c.kind == K.MEMBER_REF_EXPR:
                place(c)
            if c.kind in (K.DECL_REF_EXPR, K.TYPE_REF, K.CALL_EXPR, K.MEMBER_REF_EXPR):
                try:
                    r = c.referenced
                except Exception:
                    r = None
                if r is not None and r != cur:
                    add(r, depth)

    walk(target, 0)
    for at in sorted(cut & set(used)):      # the enum is too long to show; the values the code uses are not
        order.append((at + 1, 'enum { /* the constants used here */ ' + ', '.join(f'{n} = {v}' for n, v in used[at].items()) + ' }'))
    order.sort()
    return dict(pre=_text(src, target), deps='\n\n'.join(_squash(t) for _, t in order), helpers=helpers, externs=externs, fields=fields, omitted=len(cut))
