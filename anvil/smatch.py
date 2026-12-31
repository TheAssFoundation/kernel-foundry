# SPDX-License-Identifier: GPL-2.0-only
"""Values from Smatch (A-SM1 to A-SM5, 0.7.1; the owner's handoff of 31 December 2026 "input and return values for
Anvil, from Smatch").

No manual lists the valid values of the kernel's internal functions. Smatch (https://github.com/error27/smatch, GPL,
Dan Carpenter) is a checker that reads the C of a whole build and keeps a database: with which values every function is
called at its call sites (also the fields of structures it gets), which values it can return, and what its parameters
must be for each. Smatch runs as a separate tool (evidence/anvil-smatch/build.sh, two passes); nothing of its code is
here. This file reads its database.

THE RULE: a hint, never the truth. Smatch is wrong on some functions (it leaves out -EFAULT of
copy_from_kernel_nofault, and -1 of folio_referenced, which arrives through a callback). So its values
  - are ADDED as test inputs (`extra`: the generated and the recorded inputs stay as they are),
  - are tried as a contract of their own only where no generated input ran at all (`+known`, oracle.build_world),
  - are shown to the translator marked "from Smatch, unproven" (facts.render),
and never skip a test, never take an input away, never decide a verdict. The C stays the only judge.

Two traps of the database, both handled in `ranges`: a lone number of 16 digits or more is a made-up tag for the
address of a known object ("a valid pointer"), not a value; and rows go by function name, so static functions are
matched by their file as well (`build`).
Written with AI assistance (Claude)."""
import json, re, sqlite3
import os
from pathlib import Path

FILE = 'smatch.json.zst'
FACTS = 'smatch-facts.json.zst'      # from `smatch --facts`
PARAM_VALUE, RETURN, LIMIT = 1001, 0, 103      # Smatch's row types: values passed in; a return; a limit on a parameter for it
MOST_KEYS, MOST_VALUES, MOST_RETURNS = 80, 40, 30
_loaded = {}

_NAMED = {'ptr_max': 2 ** 64 - 1, 'long_min': -2 ** 63, 'long_max': 2 ** 63 - 1, 'ulong_max': 2 ** 64 - 1}
for _b in (8, 16, 32, 64):
    _NAMED.update({f's{_b}min': -2 ** (_b - 1), f's{_b}max': 2 ** (_b - 1) - 1, f'u{_b}max': 2 ** _b - 1})
_TOK = r'\(-\d+\)|-?\d+|[su]\d+m(?:in|ax)|ptr_max|u?long_m(?:in|ax)'
_ITEM = re.compile(rf'^({_TOK})(?:-({_TOK}))?$')


def _num(t):
    return _NAMED[t] if t in _NAMED else int(t.strip('()'))


def ranges(value):
    """A value text of Smatch as [(low, high)], unsigned or signed as written; [] when it says nothing usable.
    `0-10,(-22),s32min-(-1)` -> [(0, 10), (-22, -22), (-2**31, -1)]. A lone number of 16 digits or more is an address tag."""
    value = re.sub(r'\[[^\]]*\]', '', value or '').strip()
    out = []
    for item in (x.strip() for x in value.split(',')):
        m = _ITEM.match(item)
        if not m:
            continue
        lo = _num(m.group(1)); hi = _num(m.group(2)) if m.group(2) else lo
        if m.group(2) is None and len(m.group(1).strip('()-')) >= 16:
            continue      # the tag of an address
        if lo <= hi:
            out.append((lo, hi))
    return out


def tag(value):
    """Whether a value text is nothing but Smatch's made-up tag for an address."""
    return bool(re.fullmatch(r'\d{16,}', re.sub(r'\[[^\]]*\]', '', value or '').strip()))


def says_something(rs, bits=64):
    """Whether the ranges are narrower than "anything": not the whole type, not "a pointer or NULL"."""
    if not rs:
        return False
    for lo, hi in rs:
        if hi - lo >= 2 ** min(bits, 31) and (lo, hi) != (0, 0):      # half of all 32-bit numbers and more: nothing known
            return False
        if lo >= 4096 and hi >= 2 ** 47:
            return False
    return True


def build(db, corpus, progress=None):
    """Read Smatch's database into `corpus`/smatch.json.zst: {key: {in: [[parameter, key, [values]]], ret: [[return, [[parameter, key, value]]]]}}.
    Returns counts. Functions are matched by name, static ones by their file too."""
    from compression import zstd
    from . import census
    corpus = Path(corpus)
    con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    con.text_factory = lambda b: b.decode('utf-8', 'replace')      # some rows carry raw bytes
    files = {h: v for h, v in con.execute('select hash, value from hash_string')}

    def rel(h):
        v = files.get(h, '')
        m = re.search(r'/linux-[^/]+/(.*)$', v)
        return m.group(1) if m else v
    fns = census.load(corpus)
    by_name = {}
    for f in fns:
        by_name.setdefault(f['name'], []).append(f)
    ins, rets = {}, {}      # (name, static, file) -> ...
    for file, fn, static, par, key, value in con.execute('select file, function, static, parameter, key, value from caller_info where type=?', (PARAM_VALUE,)):
        ins.setdefault((fn, int(bool(static)), rel(file) if static else ''), {}).setdefault((par, key), {}).setdefault(value)
    for file, fn, static, rid, ret, typ, par, key, value in con.execute('select file, function, static, return_id, return, type, parameter, key, value from return_states where type in (?,?)', (RETURN, LIMIT)):
        r = rets.setdefault((fn, int(bool(static)), rel(file) if static else ''), {}).setdefault((rel(file), rid), dict(ret=ret, lim=[]))
        if typ == LIMIT:
            r['lim'].append([par, key, value])
    con.close()
    out, n_in, n_ret, n_more = {}, 0, 0, 0
    for f in fns:
        same = by_name[f['name']]
        if f.get('static'):
            if f['file'].endswith('.h'):      # inlined into many files: every file's rows, unless a .c file has its own function of that name
                own = {g['file'] for g in same if g.get('static') and not g['file'].endswith('.h')}
                ks = [k for k in (*ins, *rets) if k[0] == f['name'] and k[1] == 1 and k[2] not in own]
            else:
                ks = [(f['name'], 1, f['file'])]
        else:
            ks = [(f['name'], 0, '')]
        got_in, got_ret = {}, {}
        for k in dict.fromkeys(ks):
            for pk, vs in ins.get(k, {}).items():
                got_in.setdefault(pk, {}).update(vs)
            for r in rets.get(k, {}).values():
                got_ret.setdefault(r['ret'], []).extend(l for l in r['lim'] if l not in got_ret.get(r['ret'], []))
        row = {}
        if got_in:
            row['in'] = [[p, k, list(vs)[:MOST_VALUES]] for (p, k), vs in sorted(got_in.items(), key=lambda kv: (kv[0][0], kv[0][1]))][:MOST_KEYS]
        if got_ret:
            row['ret'] = [[r, lim[:8]] for r, lim in list(got_ret.items())[:MOST_RETURNS]]
        if row:
            out[f['key']] = row
            n_in += bool(row.get('in')); n_ret += bool(row.get('ret'))
            n_more += any(says_something(ranges(v)) for _, k, vs in row.get('in', []) for v in vs)
    (corpus / FILE).write_bytes(zstd.compress(json.dumps(out, sort_keys=True).encode(), level=9))
    _loaded.pop(str(corpus / FILE), None)
    return dict(functions=len(fns), with_rows=len(out), with_inputs=n_in, with_input_values_beyond_any=n_more, with_returns=n_ret, files=len(files))


def load(corpus):
    """{key: row} of a corpus, or {} when `anvil smatch build` has not been run for it. Read once per process."""
    p = Path(corpus) / FILE
    if os.environ.get('ANVIL_SMATCH') == '0':      # off: Anvil as without it
        return {}
    if str(p) not in _loaded:
        if not p.exists():
            return {}
        from compression import zstd
        rows = json.loads(zstd.decompress(p.read_bytes()))
        f = Path(corpus) / FACTS
        if f.exists() and os.environ.get('ANVIL_SMATCH_FACTS') != '0':      # the upgraded Smatch (--facts): what the code decides on
            for k, v in json.loads(zstd.decompress(f.read_bytes())).items():
                rows.setdefault(k, {})['f'] = v
        _loaded[str(p)] = rows
    return _loaded[str(p)]


DECIDES = ('compare', 'case', 'mask', 'truth', 'null-check', 'index', 'versus')
KEPT_KINDS = (*DECIDES, 'write', 'call', 'call-pointer', 'return', 'return-value', 'asm')
MOST_FACTS = 400


def build_facts(db, corpus):
    """Read the database of `smatch --facts` (the owner's patch, evidence/anvil-smatch/smatch-facts.patch) into
    `corpus`/smatch-facts.json.zst: {key: [[line, kind, parameter, key, steps, op, value, note]]}, in the order of the
    source. Matched on file AND function: static functions share names. Reads of fields are left out (the card has them)."""
    from compression import zstd
    from . import census
    corpus = Path(corpus)
    con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    con.text_factory = lambda b: b.decode('utf-8', 'replace')
    fns = census.load(corpus)
    keys = {(f['file'], f['name']): f['key'] for f in fns}
    once = {}
    for f in fns:
        once.setdefault(f['name'], []).append(f['key'])
    out, lost, n, fn_rows = {}, {}, 0, set()
    q = 'select file, function, line, kind, param, key, steps, op, value, note from facts order by file, function, line, col'
    for file, fn, line, kind, param, key, steps, op, value, note in con.execute(q):
        if kind == 'function':
            fn_rows.add((file, fn))
        if kind not in KEPT_KINDS:
            continue
        k = keys.get((file, fn)) or (once[fn][0] if len(once.get(fn, [])) == 1 else None)
        if k is None:
            lost[(file, fn)] = 1
            continue
        rows = out.setdefault(k, [])
        if len(rows) < MOST_FACTS:
            rows.append([line, kind, param, key, steps, op, value, (note or '').strip()]); n += 1
    (corpus / FACTS).write_bytes(zstd.compress(json.dumps(out, sort_keys=True).encode(), level=9))
    _loaded.clear()
    return dict(functions=len(fns), functions_in_the_facts=len(fn_rows), with_facts=len(out), facts_kept=n, functions_of_the_facts_not_in_the_census=len(lost),
                with_a_decision=sum(any(r[1] in DECIDES for r in v) for v in out.values()))


def _vals(text):
    """The numbers of a fact's value: `5`, `(-16)`, a case range `0-9`. Here a long number is a number (a mask), not a tag."""
    m = re.fullmatch(r'\(?(-?\d+)\)?(?:-\(?(-?\d+)\)?)?', (text or '').strip())
    return [int(x) for x in m.groups() if x is not None] if m else []


def _bits(m, most=16):
    return [1 << i for i in range(64) if m >> i & 1][:most]


def _around(kind, steps, value):
    """The values worth trying for one decision: what it compares with, one less, one more; each flag bit alone."""
    vs = _vals(value)
    mask = re.fullmatch(r'&(\d+)', steps or '')
    if steps and not mask:
        return []      # shifted or computed before the comparison: the value is not the input's
    if mask:
        m = int(mask.group(1))
        return sorted({0, m, *_bits(m), *(v for v in vs if kind in ('compare', 'case'))})
    if kind in ('compare', 'case'):
        return sorted({w for v in vs for w in (v - 1, v, v + 1)})
    if kind == 'mask':
        return sorted({0, *vs, *(b for v in vs for b in _bits(v))})
    if kind == 'index':
        return sorted({0, *(w for v in vs for w in (v - 1, v))})
    if kind in ('truth', 'null-check'):
        return [0, 1]
    return []


def _field(n, path):
    """The numeric field of an object that a key of Smatch means: `count`, or the number inside it (`count.counter`)."""
    hot = [h for h in (n or {}).get('hot', []) if h['kind'] == 'int']
    if not path:
        return next((h for h in hot if h.get('path') in ('value', '')), None)
    return next((h for h in hot if h.get('path') == path), None) or next((h for h in hot if (h.get('path') or '').startswith(path + '.')), None)


def decides(c, rec, row):
    """What the function's own text decides on (the facts), as values for this contract: the same form as `callers`, plus
    ['ptr', object, path, 'either'] for a pointer the code asks for NULL and ['ans', [[v, v]]] for what it compares the
    answers of called functions with. `always-true` and `always-false` are Smatch's opinion: such a decision counts like any."""
    if not row or not row.get('f') or not c.get('world'):
        return []
    nodes = {n['id']: n for n in c['world']['nodes']}
    named = {n['name']: n for n in c['world']['nodes']}
    by = {p['name']: p for p in c['params']}
    got, ptrs, ans = {}, {}, set()
    for line, kind, par, key, steps, op, value, note in row['f']:
        if kind not in DECIDES or kind == 'versus':
            continue
        vs = _around(kind, steps, value)
        if par == -3:
            ans.update(vs)
            continue
        n = path = None
        if 0 <= par < len(rec['params']):
            p = by.get(rec['params'][par]['name'])
            if p is None:
                continue
            if key == '$':
                if p['role'] == 'int' and vs:
                    got.setdefault(('int', p['name']), set()).update(vs)
                continue
            if not key.startswith('$->') or p['role'] != 'node' or p.get('at', 0):
                continue
            n, path = nodes.get(p['node']), key[3:]
        elif par == -1:      # a kernel variable the test holds as an object
            m = re.match(r'(\w+)(?:\.|->)?(.*)$', key)
            n, path = (named.get(m.group(1)), m.group(2)) if m else (None, None)
        while n is not None and path and '->' in path:
            head, path = path.split('->', 1)
            q = next((q for q in n['ptrs'] if q.get('path') == head and q['to'] == 'node'), None)
            n = nodes.get(q['ref']) if q else None
        if n is None:
            continue
        q = next((q for q in n.get('ptrs', []) if q.get('path') == path and q.get('choice')), None)
        if q is not None:
            ptrs[(n['name'], path)] = 'either'
            continue
        h = _field(n, path)
        if h is not None and vs:
            got.setdefault(('hot', n['name'], h['path']), set()).update(vs)
    out = [[*k, [[v, v] for v in sorted(vs)[:MOST_VALUES]]] for k, vs in got.items()]
    out += [['ptr', a, b, say] for (a, b), say in ptrs.items()]
    if ans:
        out.append(['ans', [[v, v] for v in sorted(ans)[:MOST_VALUES]]])
    return out


def hints(c, rec, row):
    """Everything Smatch gives for this contract: the values callers pass (`callers`, stock Smatch) and the values the
    code decides on (`decides`, the facts). One entry per integer, field and pointer; where both speak of a pointer, the
    code's question wins (it asks for NULL: both are tried)."""
    out = {}
    for h in (*callers(c, rec, row), *decides(c, rec, row)):
        k = tuple(h[:-1])
        if h[0] == 'ptr':      # callers always pass an object (or never one) AND the code asks: mostly what callers pass
            out[k] = [*k, out[k][-1] + '?'] if k in out and h[-1] == 'either' and out[k][-1] in ('object', 'null') else h if k not in out else out[k]
        elif k in out:
            out[k] = [*k, [list(r) for r in dict.fromkeys(tuple(r) for r in (*out[k][-1], *h[-1]))][:MOST_VALUES * 2]]
        else:
            out[k] = [*k, [list(r) for r in h[-1]]]
    return list(out.values())


def callers(c, rec, row):
    """What Smatch's input values say about this contract: [['int', parameter name, [[low, high]]], ['hot', object name,
    field path, [[low, high]]]]. Only values narrower than "anything", only fields the contract names."""
    if not row or not c.get('world'):
        return []
    nodes = {n['id']: n for n in c['world']['nodes']}
    by = {p['name']: p for p in c['params']}
    out = []
    for par, key, values in row.get('in', []):
        if not isinstance(par, int) or par < 0 or par >= len(rec['params']):
            continue
        p = by.get(rec['params'][par]['name'])
        rs = [r for v in values for r in ranges(v)]
        if p is not None and not rs and values and all(tag(v) for v in values):
            rs = [(4096, 2 ** 64 - 1)]      # only address tags: "a valid pointer"
        if p is None or not rs:
            continue
        if key == '$' and p['role'] == 'int':
            if says_something(rs, p.get('bits', 64)):
                out.append(['int', p['name'], sorted(set(rs))[:MOST_VALUES]])
            continue
        if not key.startswith('$->') or p['role'] != 'node' or p.get('at', 0):
            continue
        n, path = nodes.get(p['node']), key[3:]
        while n is not None and '->' in path:      # through a pointer the contract names
            head, path = path.split('->', 1)
            q = next((q for q in n['ptrs'] if q.get('path') == head and q['to'] == 'node'), None)
            n = nodes.get(q['ref']) if q else None
        q = next((q for q in (n or {}).get('ptrs', []) if q.get('path') == path and q.get('choice')), None)
        if q is not None:      # a pointer the input may leave NULL: callers always pass an object, or never one
            if all(lo > 0 for lo, hi in rs):
                out.append(['ptr', n['name'], path, 'object'])
            elif all(lo == hi == 0 for lo, hi in rs):
                out.append(['ptr', n['name'], path, 'null'])
            continue
        h = next((h for h in (n or {}).get('hot', []) if h['kind'] == 'int' and h.get('path') == path), None)
        if h is not None and says_something(rs, h['bits']):
            out.append(['hot', n['name'], path, sorted(set(rs))[:MOST_VALUES]])
    return out


def generator(c, fn_text, seed, known, share=1.0):
    """A generator of inputs in which the named integers, fields and pointers take one of Smatch's values (an end of a
    range or something inside) and the stand-ins for called functions answer with the values the code compares answers
    with. `share`: in this share of the inputs; the others are as the ordinary generator makes them."""
    from . import vectors
    from .contract import MAXCAP

    class Known(vectors.WorldGen):
        ints = {k[1]: k[2] for k in known if k[0] == 'int'}
        hots = {(k[1], k[2]): k[3] for k in known if k[0] == 'hot'}
        ptrs = {(k[1], k[2]): k[3] for k in known if k[0] == 'ptr'}
        answers = [r for k in known if k[0] == 'ans' for r in k[1]]
        on = True

        def vector(self):
            self.on = self.rng.random() < share
            return super().vector()

        def pick(self, rs, bits):
            lo, hi = self.rng.choice(rs)
            r = self.rng.random()
            v = lo if r < .35 or lo == hi else hi if r < .6 else self.rng.randint(lo, min(hi, lo + 64)) if r < .8 else self.rng.randint(lo, hi)
            return v & ((1 << bits) - 1)

        def absent(self, n, p, share):
            say = self.ptrs.get((n['name'], p.get('path')))
            r = super().absent(n, p, share)      # the same random numbers are used either way
            if say is None or not self.on or self.rng.random() >= .9:
                return r
            if say.endswith('?'):
                return int(say == 'null?') ^ int(self.rng.random() < .15)
            return int(self.rng.random() < .5) if say == 'either' else int(say == 'null')

        def integer(self, p, small=None):
            rs = self.ints.get(p.get('name')) if p.get('role') else None
            if rs and self.on and self.rng.random() < .8:
                v = self.pick(rs, p.get('bits', 64))
                return v % (MAXCAP + 1) if p.get('governs') else v
            return super().integer(p)

        def value(self, bits, signed, bl=False):
            rs = self.hots.get(getattr(self, 'here', None))
            self.here = None      # one field, one value: an array's elements that follow are not this field
            if rs and not bl and self.on and self.rng.random() < .8:
                return self.pick(rs, bits)
            return super().value(bits, signed, bl)

        def answer(self):
            if self.answers and self.on and self.rng.random() < .5:
                return self.pick(self.answers, 64)
            return super().answer()
    return Known(dict(c, mood=c.get('mood') or 'wild'), fn_text, seed)


HALF = 0.5      # the owner's handoff: "in about half of the inputs and leave the rest as they are"


def only(c, fn_text, key, tune=1500, held=700, share=HALF):
    """Inputs made with Smatch's values, in `share` of them: for the contract `+known` (a function no generated input ran
    on) and for the checker's added stage (check.known)."""
    sets = []
    for label, n in (('tune', tune), ('held', held)):
        g, seen = generator(c, fn_text, f'{key}:known:{label}', c['known'], share), {}
        for _ in range(n * 3):
            if len(seen) >= n:
                break
            seen.setdefault(g.vector())
        sets.append(list(seen))
    first = set(sets[0])
    return sets[0], [v for v in sets[1] if v not in first]


def render(row, rec, most=1800):
    """The lines for the fact card: marked as unproven. '' without rows."""
    if not row:
        return ''
    L = ['- From Smatch, UNPROVEN (a checker\'s reading of the whole build; it misses values that arrive through callbacks and fault handlers: a hint, the code above is right):']
    names = [p['name'] for p in rec.get('params', [])]
    shown = 0
    for par, key, values in row.get('in', []):
        rs = [r for v in values for r in ranges(v)]
        if not isinstance(par, int) or not 0 <= par < len(names) or not says_something(rs):
            continue
        txt = ', '.join(str(a) if a == b else f'{a}..{b}' for a, b in sorted(set(rs))[:10])
        L.append(f"  - callers pass `{key.replace('$', names[par], 1)}` = {txt}"); shown += 1
        if shown >= 14:
            break
    rets = [(r, lim) for r, lim in row.get('ret', []) if ranges(r) and says_something(ranges(r))]
    if rets:
        L.append('  - returns seen: ' + '; '.join(', '.join(str(a) if a == b else f'{a}..{b}' for a, b in ranges(r)[:6]) for r, _ in rets[:12]))
    text = '\n'.join(L) if len(L) > 1 else ''
    more = render_facts(row.get('f'), rec)
    return (text[:most] + ('\n' if text and more else '') + more)


def render_facts(rows, rec, most=3800):
    """The facts of `smatch --facts` for the card, each with its line: what the function decides on, what it changes,
    what it calls with which arguments. '' without facts."""
    if not rows:
        return ''
    names = [p['name'] for p in rec.get('params', [])]

    def who(par, key):
        if 0 <= par < len(names):
            return key.replace('$', names[par], 1)
        return f'what `{key}` returns' if par == -3 else key

    def arg(a):
        m = re.match(r'(&?)(-?\d+):(.*)$', a.strip())
        return m.group(1) + who(int(m.group(2)), m.group(3)) if m else a.strip()
    dec, wr, calls = {}, [], []
    for line, kind, par, key, steps, op, value, note in rows:
        if kind in DECIDES and (par >= 0 or par in (-1, -3)):
            name = re.search(r'name=(\S+)', note)
            t = {'truth': 'zero or not', 'null-check': 'NULL or not'}.get(kind) or (f'{op} `{who(par, value)}`' if kind == 'versus' else f"{'case ' if kind == 'case' else 'array of ' if kind == 'index' else ''}{'' if kind in ('case', 'index') else op + ' '}{value}")
            t = (f'({steps}) ' if steps else '') + t + (f' {name.group(1)}' if name else '') + (' [Smatch never walked this line]' if 'unseen' in note or 'source' == note else '')
            d = dec.setdefault(who(par, key), {})
            d.setdefault(t, []).append(line)
        elif kind == 'write' and (par >= 0 or par == -1):
            wr.append(f"`{who(par, key)}` {op} {value or (arg(note[5:]) if note.startswith('from=') else '...')} (line {line})")
        elif kind in ('call', 'call-pointer'):
            calls.append(f"`{key if kind == 'call' else '(*' + who(par, key) + ')'}({', '.join(arg(a) for a in value.split(', ')) if value else ''})` line {line}")
    L = [f"- From Smatch's reading of the source (`--facts`; file {rec.get('file', '')}, each with its line; a hint, the code above is right):"]
    for k, d in list(dec.items())[:24]:
        L.append(f"  - decides on `{k}`: " + '; '.join(f"{t} (line {', '.join(map(str, ls[:3]))})" for t, ls in list(d.items())[:8]))
    if wr:
        L.append('  - writes: ' + '; '.join(wr[:16]) + (' ...' if len(wr) > 16 else ''))
    if calls:
        L.append('  - calls, in the order of the text: ' + '; '.join(calls[:24]) + (' ...' if len(calls) > 24 else ''))
    return '\n'.join(L)[:most] if len(L) > 1 else ''
