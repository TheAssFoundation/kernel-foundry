# SPDX-License-Identifier: GPL-2.0-only
"""Read one preprocessed translation unit with libclang and describe every
function it defines as a complete unit: the whole body, its signature, what it
touches, and the exact declarations a reader needs to understand it.

No text heuristics decide where a function starts or ends; the compiler's own
parser does. A function is never split."""
import bisect, json, posixpath, re
from pathlib import Path
from compression import zstd
import clang.cindex as ci
from clang.cindex import CursorKind as K, TypeKind as T

# Flags that change how C is parsed or what it means. Everything else in the
# Kbuild command (warnings, include paths, code model) is irrelevant after -E.
PARSE = re.compile(r'^(-std=|-fshort-wchar|-funsigned-char|-fsigned-char|-fms-|-m64$|-fno-strict-aliasing|-fstrict-flex-arrays|'
                   r'-fexperimental-late-parse-attributes|--target=|-ffreestanding|-fno-builtin|-fno-common)')
INT_KINDS = {T.BOOL: 8, T.CHAR_U: 8, T.UCHAR: 8, T.CHAR_S: 8, T.SCHAR: 8, T.USHORT: 16, T.SHORT: 16, T.UINT: 32, T.INT: 32,
             T.ULONG: 64, T.LONG: 64, T.ULONGLONG: 64, T.LONGLONG: 64, T.ENUM: 32, T.CHAR16: 16, T.CHAR32: 32, T.WCHAR: 16}
SIGNED = {T.CHAR_S, T.SCHAR, T.SHORT, T.INT, T.LONG, T.LONGLONG}


def parse_flags(flags):
    return [f for f in flags if PARSE.match(f)]


def load_i(corpus, h):
    return zstd.decompress((Path(corpus) / 'i' / (h + '.i.zst')).read_bytes())


class LineMap:
    """Map a line of the .i back to (original file, original line) from the # markers."""
    MARK = re.compile(rb'^# (\d+) "((?:[^"\\]|\\.)*)"')

    def __init__(self, text):
        self.starts, self.where = [], []
        for n, line in enumerate(text.split(b'\n'), 1):
            if line.startswith(b'# '):
                m = self.MARK.match(line)
                if m:
                    self.starts.append(n + 1); self.where.append((m.group(2).decode(errors='replace'), int(m.group(1))))

    def origin(self, line):
        i = bisect.bisect_right(self.starts, line) - 1
        if i < 0:
            return ('', line)
        f, base = self.where[i]
        return (f, base + line - self.starts[i])


def scalar(t):
    """(bits, signed) for an integer-like canonical type, else None."""
    c = t.get_canonical()
    if c.kind in INT_KINDS:
        if c.kind == T.ENUM:
            u = c.get_declaration().enum_type.get_canonical()
            return (INT_KINDS.get(u.kind, 32), u.kind in SIGNED)
        return (INT_KINDS[c.kind], c.kind in SIGNED)
    return None


def describe_type(t):
    """A small, JSON-safe description of a parameter or return type."""
    c = t.get_canonical()
    s = scalar(t)
    if s:
        return dict(kind='bool' if c.kind == T.BOOL else 'int', bits=s[0], signed=s[1], c=t.spelling)
    if c.kind == T.VOID:
        return dict(kind='void', c=t.spelling)
    if c.kind == T.POINTER:
        p = c.get_pointee()
        ps = scalar(p)
        d = dict(kind='ptr', c=t.spelling, const=p.is_const_qualified())
        if ps:
            d.update(to='int', bits=ps[0], signed=ps[1], char=p.kind in (T.CHAR_U, T.CHAR_S, T.UCHAR, T.SCHAR))
        elif p.kind == T.VOID:
            d.update(to='void')
        elif p.kind == T.RECORD:
            d.update(to='record', record=p.spelling)
        elif p.kind in (T.FUNCTIONPROTO, T.FUNCTIONNOPROTO):
            d.update(to='fn')
        elif p.kind == T.POINTER:
            d.update(to='ptr')
        else:
            d.update(to='other')
        return d
    return dict(kind='other', c=t.spelling, canon=c.kind.name)


def text_of(src, cur):
    e = cur.extent
    return src[e.start.offset:e.end.offset].decode(errors='replace')


def analyse(corpus, tu_row, index=None):
    """Return one record per function defined in this translation unit."""
    src = load_i(corpus, tu_row['i'])
    lines = LineMap(src)
    index = index or ci.Index.create()
    name = 'unit.i'
    tu = index.parse(name, args=['-x', 'cpp-output', *parse_flags(tu_row['flags']), '-Wno-everything'],
                     unsaved_files=[(name, src.decode('utf8', 'surrogateescape'))],
                     options=ci.TranslationUnit.PARSE_SKIP_FUNCTION_BODIES * 0)
    errors = [d.spelling for d in tu.diagnostics if d.severity >= ci.Diagnostic.Error][:5]
    main_src = tu_row['source']
    out, defs = [], {}
    for cur in tu.cursor.get_children():
        if cur.kind == K.FUNCTION_DECL and cur.is_definition():
            defs[cur.spelling] = cur
    for cur in tu.cursor.get_children():
        if cur.kind != K.FUNCTION_DECL or not cur.is_definition():
            continue
        f, line = lines.origin(cur.extent.start.line)
        _, end = lines.origin(cur.extent.end.line)
        # One file, one spelling (29 Dec 2026): a header reached as `amd/../perf_event.h` is `perf_event.h`. Compared as the
        # compiler spelled it, each such spelling made a function of its own: 392 functions were stored two or four times.
        f = posixpath.normpath(f.replace('/k/linux-7.3.8/', ''))
        rec = dict(name=cur.spelling, file=f, line=line, end=end, tu=tu_row['obj'], own=(f == main_src),
                   static=cur.storage_class == ci.StorageClass.STATIC, inline='inline' in text_of(src, cur)[:200].split('(')[0],
                   ret=describe_type(cur.result_type), variadic=_variadic(cur),
                   params=[dict(name=p.spelling or f'a{i}', **describe_type(p.type)) for i, p in enumerate(cur.get_arguments())],
                   start=cur.extent.start.offset, stop=cur.extent.end.offset)
        try:
            rec.update(body_features(cur, defs))
        except Exception as e:  # one odd function is recorded as unreadable; the rest of the unit is kept
            rec.update(calls=[], externs=[], reads=[], writes=[], types=[], asm=True, indirect=False, goto=False, loops=0, stmts=0,
                       derefs=0, casts_ptr_int=False, va=False, labels_addr=False, unreadable=f'{type(e).__name__}: {e}'[:200])
        if rec['asm']:
            body = text_of(src, cur)
            # BUG()/WARN() are inline asm (ud2 plus a table entry). Those trap in the oracle and are handled there.
            rec['trap_only'] = len(re.findall(r'\b(?:__asm__|asm)\b', body)) <= len(re.findall(r'__bug_table', body))
        out.append(rec)
    exported = [c.spelling for c in tu.cursor.get_children()
                if c.kind == K.VAR_DECL and c.is_definition() and c.storage_class != ci.StorageClass.STATIC]
    return dict(obj=tu_row['obj'], source=main_src, errors=errors, functions=out, globals=exported)


def _variadic(cur):
    t = cur.type.get_canonical()
    return t.kind == T.FUNCTIONPROTO and t.is_function_variadic()


def body_features(fn, defs):
    calls, externs, globals_r, globals_w, types = set(), set(), set(), set(), set()
    feat = dict(asm=False, indirect=False, goto=False, loops=0, stmts=0, derefs=0, casts_ptr_int=False, va=False, labels_addr=False)
    local = set()

    def note_global(ref, written):
        d = ref.referenced
        if d is None or d.kind != K.VAR_DECL:
            return
        if d.semantic_parent is not None and d.semantic_parent.kind == K.FUNCTION_DECL and d.storage_class != ci.StorageClass.STATIC:
            return  # plain local
        if d.semantic_parent is not None and d.semantic_parent.kind == K.FUNCTION_DECL:
            (globals_w if True else globals_r).add('static-local:' + d.spelling)  # function-static state
            return
        const = d.type.is_const_qualified() or (d.type.get_canonical().kind == T.CONSTANTARRAY and d.type.get_canonical().element_type.is_const_qualified())
        (globals_r if const and not written else globals_w if written or not const else globals_r).add(d.spelling)

    def walk(c, lhs=False):
        k = c.kind
        feat['stmts'] += k.is_statement()
        if k in (K.ASM_STMT, K.MS_ASM_STMT):
            feat['asm'] = True
        elif k in (K.FOR_STMT, K.WHILE_STMT, K.DO_STMT):
            feat['loops'] += 1
        elif k in (K.GOTO_STMT, K.INDIRECT_GOTO_STMT):
            feat['goto'] = True
        elif k == K.ADDR_LABEL_EXPR:
            feat['labels_addr'] = True
        elif k == K.CALL_EXPR:
            d = c.referenced
            if d is None or d.kind != K.FUNCTION_DECL:
                feat['indirect'] = True
            else:
                n = d.spelling
                calls.add(n)
                if n not in defs and not n.startswith('__builtin_'):
                    externs.add(n)
                if n.startswith('__builtin_va_'):
                    feat['va'] = True
        elif k == K.DECL_REF_EXPR:
            note_global(c, lhs)
        elif k == K.UNARY_OPERATOR and any(t.spelling == '*' for t in list(c.get_tokens())[:1]):
            feat['derefs'] += 1
        elif k in (K.ARRAY_SUBSCRIPT_EXPR, K.MEMBER_REF_EXPR):
            feat['derefs'] += 1
        elif k == K.CSTYLE_CAST_EXPR:
            a, b = c.type.get_canonical().kind, next(iter(c.get_children()), c).type.get_canonical().kind
            if (a == T.POINTER) != (b == T.POINTER) and T.VOID not in (a, b):
                feat['casts_ptr_int'] = True
        elif k == K.TYPE_REF:
            types.add(c.spelling)
        kids = list(c.get_children())
        assign = k in (K.BINARY_OPERATOR, K.COMPOUND_ASSIGNMENT_OPERATOR) and len(kids) == 2 and _is_assignment(c, kids)
        incdec = k == K.UNARY_OPERATOR and _is_incdec(c)
        addr = k == K.UNARY_OPERATOR and any(t.spelling == '&' for t in list(c.get_tokens())[:1])
        for i, ch in enumerate(kids):
            walk(ch, lhs=(assign and i == 0) or incdec or addr or (lhs and k in (K.PAREN_EXPR, K.ARRAY_SUBSCRIPT_EXPR, K.MEMBER_REF_EXPR, K.UNEXPOSED_EXPR)))

    walk(fn)
    return dict(calls=sorted(calls), externs=sorted(externs), reads=sorted(globals_r), writes=sorted(globals_w), types=sorted(types), **feat)


def _is_assignment(c, kids):
    if c.kind == K.COMPOUND_ASSIGNMENT_OPERATOR:
        return True
    # the operator token sits between the two operands
    end0 = kids[0].extent.end.offset
    for t in c.get_tokens():
        if t.extent.start.offset >= end0:
            return t.spelling == '='
    return False


def _is_incdec(c):
    toks = [t.spelling for t in c.get_tokens()]
    return bool(toks) and (toks[0] in ('++', '--') or toks[-1] in ('++', '--'))


# ---- tiers: how much machinery a function needs before it can be checked alone ----
def tier(rec):
    """Static first guess. The oracle stage confirms or demotes it by actually linking and running the C."""
    why = []
    if rec['asm'] and not rec.get('trap_only'): why.append('inline asm')
    if rec['variadic'] or rec['va']: why.append('variadic')
    if rec['indirect']: why.append('indirect call')
    if rec['labels_addr']: why.append('computed goto')
    kinds = [p['kind'] for p in rec['params']] + [rec['ret']['kind']]
    if 'other' in kinds: why.append('aggregate or float by value')
    if why:
        return 'T4', why
    if rec['writes']:
        return 'T3', ['global state: ' + ', '.join(rec['writes'][:4])]
    ptrs = [p for p in rec['params'] if p['kind'] == 'ptr']
    if rec['ret']['kind'] == 'ptr' and not ptrs:
        return 'T3', ['returns a pointer it did not receive']
    hard = [p for p in ptrs if p.get('to') not in ('int', 'void')]
    if hard:
        return 'T2', ['pointer to ' + ', '.join(sorted({p.get('record', p['to']) for p in hard}))]
    if ptrs or rec['ret']['kind'] == 'ptr':
        return 'T1', []
    return 'T0', []


def _one(args):
    corpus, row = args
    try:
        return analyse(corpus, row)
    except Exception as e:  # a unit libclang cannot digest is recorded, the census continues
        return dict(obj=row['obj'], source=row['source'], errors=[f'{type(e).__name__}: {e}'[:300]], functions=[])


def run_all(corpus, jobs=8, only=None):
    """Census of a whole corpus. Returns (functions, unit_errors). Header functions are kept once."""
    import multiprocessing as mp
    rows = [json.loads(l) for l in (Path(corpus) / 'tu.jsonl').read_text().splitlines()]
    if only:
        rows = [r for r in rows if re.search(only, r['obj'])]
    seen, fns, errs, symbols = set(), [], {}, {}
    with mp.get_context('fork').Pool(jobs) as pool:
        for unit in pool.imap(_one, [(str(corpus), r) for r in rows], chunksize=1):
            if unit['errors']:
                errs[unit['obj']] = unit['errors']
            for g in unit.get('globals', []):
                symbols.setdefault(g, []).append(unit['obj'])
            for f in unit['functions']:
                if not f['static']:
                    symbols.setdefault(f['name'], [])
                    if unit['obj'] not in symbols[f['name']] and not (f['inline'] and not f['own']):
                        symbols[f['name']].append(unit['obj'])
                ident = (f['file'], f['name'], f['line'])
                if ident in seen:
                    continue
                seen.add(ident)
                f['tier'], f['tier_why'] = tier(f)
                f['key'] = f"{f['file']}::{f['name']}"
                fns.append(f)
    dup = {}
    for f in fns:
        dup.setdefault(f['key'], []).append(f)
    for k, group in dup.items():
        if len(group) > 1:  # same name twice in one file (config variants): keep them apart
            for f in group:
                f['key'] = f"{k}@{f['line']}"
    return fns, errs, symbols


def save(corpus, fns, errs, symbols):
    (Path(corpus) / 'symbols.json').write_text(json.dumps({k: v for k, v in sorted(symbols.items()) if v}, separators=(',', ':')))
    p = Path(corpus) / 'census.jsonl.zst'
    p.write_bytes(zstd.compress('\n'.join(json.dumps(f, sort_keys=True) for f in fns).encode(), level=9))
    (Path(corpus) / 'census-errors.json').write_text(json.dumps(errs, indent=1, sort_keys=True))


def load_symbols(corpus):
    return json.loads((Path(corpus) / 'symbols.json').read_text())


def raw(corpus):
    """The records exactly as the census file has them. Only `anvil doubles` needs these."""
    return [json.loads(l) for l in zstd.decompress((Path(corpus) / 'census.jsonl.zst').read_bytes()).decode().splitlines()]


def plain_key(key):
    """The key with its file spelled one way: `a/b/../c.h::f` is `a/c.h::f`."""
    f, sep, name = key.partition('::')
    return posixpath.normpath(f) + sep + name if sep else key


def single(fns, chosen=None):
    """One record per function. A census written before 29 December 2026 has a header function once for every way its
    file was spelled (`mm/vma.h`, `fs/../mm/vma.h`, `kernel/../mm/vma.h`, ...): same file, same line, same function.
    The one whose file was spelled plainly stands for all, unless `chosen` (plain key -> the old key whose stored result
    was kept, written by `anvil doubles`) names another; the others' keys are in `was`."""
    chosen, groups = chosen or {}, {}
    for f in fns:
        groups.setdefault((posixpath.normpath(f['file']), f['name'], f['line']), []).append(f)
    out = []
    for (plain, _, _), group in groups.items():
        key = plain_key(group[0]['key'])
        group.sort(key=lambda f: (f['key'] != chosen.get(key), f['file'] != plain, f['key']))
        f = group[0]
        if len(group) > 1 or f['file'] != plain:
            f = dict(f, file=plain, key=key, was=sorted(g['key'] for g in group if g['key'] != key))
        out.append(f)
    seen = {}
    for f in out:
        seen.setdefault(f['key'], []).append(f)
    for k, group in seen.items():
        if len(group) > 1:      # two functions of one name in one file, told apart only by the spelling until now
            for f in group:
                f['was'] = sorted(set(f.get('was', [])) | {f['key']})
                f['key'] = f"{k}@{f['line']}"
    return out


def chosen(corpus):
    p = Path(corpus) / 'doubles.json'
    return json.loads(p.read_text()) if p.exists() else {}


def load(corpus):
    return single(raw(corpus), chosen(corpus))


def host_units(corpus):
    """Units of the build that are programs for the build machine (modpost, kconfig, relocs, ...), not kernel code: the
    kernel compiles its own code with -D__KERNEL__ and these without. Their functions are not Anvil's work."""
    out = set()
    with open(Path(corpus) / 'tu.jsonl') as f:
        for line in f:
            u = json.loads(line)
            if '-D__KERNEL__' not in u.get('flags', []):
                out.add(u['obj'])
    return out

