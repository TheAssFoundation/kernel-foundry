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
        _loaded[str(p)] = json.loads(zstd.decompress(p.read_bytes()))
    return _loaded[str(p)]


def hints(c, rec, row):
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


def generator(c, fn_text, seed, known):
    """A generator of inputs whose named integers take, nine times in ten, one of Smatch's values (an end of a range or
    something inside); everything else is as the ordinary generator makes it."""
    from . import vectors
    from .contract import MAXCAP

    class Known(vectors.WorldGen):
        ints = {k[1]: k[2] for k in known if k[0] == 'int'}
        hots = {(k[1], k[2]): k[3] for k in known if k[0] == 'hot'}

        def pick(self, rs, bits):
            lo, hi = self.rng.choice(rs)
            r = self.rng.random()
            v = lo if r < .35 or lo == hi else hi if r < .6 else self.rng.randint(lo, min(hi, lo + 64)) if r < .8 else self.rng.randint(lo, hi)
            return v & ((1 << bits) - 1)

        ptrs = {(k[1], k[2]): k[3] for k in known if k[0] == 'ptr'}

        def absent(self, n, p, share):
            say = self.ptrs.get((n['name'], p.get('path')))
            r = super().absent(n, p, share)      # the same random numbers are used either way
            return r if say is None or self.rng.random() >= .9 else int(say == 'null')

        def integer(self, p, small=None):
            rs = self.ints.get(p.get('name')) if p.get('role') else None
            if rs and self.rng.random() < .9:
                v = self.pick(rs, p.get('bits', 64))
                return v % (MAXCAP + 1) if p.get('governs') else v
            return super().integer(p)

        def value(self, bits, signed, bl=False):
            rs = self.hots.get(getattr(self, 'here', None))
            self.here = None      # one field, one value: an array's elements that follow are not this field
            if rs and not bl and self.rng.random() < .9:
                return self.pick(rs, bits)
            return super().value(bits, signed, bl)
    return Known(dict(c, mood=c.get('mood') or 'wild'), fn_text, seed)


def only(c, fn_text, key, tune=1500, held=700):
    """Inputs for the contract `+known`: every one made with Smatch's values (for functions no generated input ran on)."""
    sets = []
    for label, n in (('tune', tune), ('held', held)):
        g, seen = generator(c, fn_text, f'{key}:known:{label}', c['known']), {}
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
    return text[:most]
