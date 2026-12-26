#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Why is a stored result weak? Every damaged copy the checker looks at, what becomes of it, and for each copy that
survives: do the test inputs ever get to the damaged part at all?

    python3 -B weak_look.py KEY_OR_PART [--all]            one function
    python3 -B weak_look.py --sample N [--newest]          N stored results, with a summary at the end
        [--states weak] [--match REGEX] [--keys FILE] [--seed 1] [--jobs 4] [--json FILE]
    common: [--state FOLDER] [--no-reach] [--rejected]

Run from the repository root: it uses that checkout's own anvil/check.py, the stored Rust and the stored oracle. It
opens the database read-only, compiles in a temporary folder with a temporary object cache and writes nothing into
out/anvil. No model is called. Written for Anvil 0.5.1. It judges each function again, so it needs the processor: run
it while the engine is idle, or with --jobs 2.

What the survivors mean:
  never run               no input the checker used gets to the damaged part. The inputs are too thin for this function.
                          Another model writes another translation of the same C; the same inputs still do not get there.
  run rarely              fewer than 1 input in 100 gets there, and none of those few shows the difference.
  run often, same answer  many inputs get there and the damaged copy still prints what the C prints: a boundary value
                          nobody tests, a value nothing depends on, or an effect the comparison does not see.
  could not tell          no trap could be placed there (a constant, a macro argument, a match pattern), or only at the
                          start of the whole statement.

How it is measured: a copy of the translation with one `int3` instruction in front of the damaged part (the side of
the `&&` or `||` it is in, the bracket, the argument, the assigned value, the condition or the match arm) is built by
the checker's own build_candidate and run on the same inputs. An input on which that copy stops with SIGTRAP gets
there. A damaged copy and the translation run the same way until the damaged part is first worked out, so this holds
for the copy too.

--rejected looks at the rejected copies as well. A copy can only be told from the translation by an input that gets
to its damage, so a rejected copy whose damage no counted input reaches was not rejected by those inputs. Such a copy
is run again on the counted inputs alone. If it then survives, it had been rejected only because it hangs on inputs
the C refuses: the driver gives up after 12 hangs and writes off every input that follows. If it is rejected again,
this tool is wrong about where the damage is, says so, and ends with status 1.

test_weak_look.py beside this file tests where the traps go."""
import argparse, collections, functools, json, os, random, re, shutil, sqlite3, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, os.getcwd())
from compression import zstd
from anvil import census, check as checker, oracle as oracles

TRAP, HIT = 'unsafe { core::arch::asm!("int3") };', '!sig 5'
TIERS = [('augment', 'boundary inputs'), ('reshape', 'other pointer shapes'), ('reach', 'fuzzer inputs')]
local = threading.local()
real = {n: getattr(checker, n) for n in ('build_candidate', 'mutation_score', 'settle', '_answered', 'augment', 'reshape', 'reach') if hasattr(checker, n)}


def ctx():
    return getattr(local, 'ctx', None)


# ---- watch the checker work, without changing what it does ----------------------
def build(oracle, units, rec, src, work, name='cand', **kw):
    out = real['build_candidate'](oracle, units, rec, src, work, name, **kw)
    c = ctx()
    if c is not None and re.fullmatch(r'm\d+', name):
        c['copies'][int(name[1:])] = dict(text=src, verdict=out[1])
    return out


def score(*a, **kw):
    res = real['mutation_score'](*a, **kw)
    c = ctx()
    if c is not None:
        c['base'], c['alive0'] = (res[0], res[1]), [k for k, _ in res[2]]
    return res


def settle(oracle, work):
    out = real['settle'](oracle, work)
    if ctx() is not None:
        ctx()['oracle'] = out[0]
    return out


def answered(vs, cl, work):
    out = real['_answered'](vs, cl, work)
    c = ctx()
    if c is not None and out:
        f = Path(work) / f"look-{len(c['sets'])}.bin"
        shutil.copyfile(Path(work) / 'extra.bin', f)
        c['sets'][c.get('tier') or f'extra{len(c["sets"])}'] = dict(file=f, expected=out[1], n=len(out[0]), vs=list(out[0]))
    return out


def tier(name):
    f = real[name]

    @functools.wraps(f)          # the checker files the inputs under the function's name
    def g(*a, **kw):
        c = ctx()
        old = c.get('tier') if c is not None else None
        if c is not None:
            c['tier'] = name
        try:
            return f(*a, **kw)
        finally:
            if c is not None:
                c['tier'] = old
    return g


checker.build_candidate, checker.mutation_score = build, score
if 'settle' in real:
    checker.settle = settle
if '_answered' in real:
    checker._answered = answered
for _n, _ in TIERS:
    if _n in real:
        setattr(checker, _n, tier(_n))


# ---- where a copy was damaged, and a trap for that place ---------------------------
def edit(src, new):
    """(line index, first and one-past-last character of the damaged piece, the line before, what took its place)."""
    n = min(len(src), len(new))
    a = next((i for i in range(n) if src[i] != new[i]), n)
    tail = next((i for i in range(n - a) if src[-1 - i] != new[-1 - i]), n - a)
    b = max(a, len(src) - tail)
    i = src.count('\n', 0, a)
    old, now = src.split('\n'), new.split('\n')
    if len(now) == len(old):
        return i, a, b, old[i].strip(), now[i].strip() or '(statement left out)'
    return i, a, b, old[i].strip(), '(the edit joins or removes lines)'


def mask(src):
    """The text with comments, strings and character constants blanked: brackets and operators in them are not code."""
    return re.sub(r"//[^\n]*|/\*.*?\*/|\"(?:[^\"\\]|\\.)*\"|b?'(?:[^'\\\n]|\\.)'", lambda m: re.sub(r'[^\n]', ' ', m.group()), src, flags=re.S)


def binary(text, at):
    """Is the `&&` or `||` at this place an operator between two values (and not a closure or a reference)?"""
    before = text[:at].rstrip()
    return bool(before) and (before[-1].isalnum() or before[-1] in '_)]}')


def piece(text, a, b):
    """The smallest part of the code around text[a:b] that is worked out as a whole: one side of a `&&` or `||`, the
    inside of a pair of brackets, an argument, the value of an assignment, a condition, the value of a match arm.
    `text` is masked. A trap at its start stops the program exactly when the damaged part is about to be worked out."""
    depth, i, left = 0, a, 0
    while i > 0:
        ch = text[i - 1]
        if ch in ')]}':
            if ch == '}' and depth == 0 and text[i:a].strip(' \t').startswith('\n'):
                left = i; break                    # a block that ends its line ends a statement
            depth += 1
        elif ch in '([{':
            if depth == 0:
                left = i; break
            depth -= 1
        elif depth == 0:
            two = text[max(0, i - 2):i]
            if two in ('&&', '||') and binary(text, i - 2) or two == '=>' or ch in ';,':
                left = i; break
            if ch == '=' and text[i - 2:i - 1] not in ('=', '!', '<', '>') and text[i:i + 1] not in ('=', '>'):
                left = i; break                    # an assignment, also `+=`
            if ch == ':' and text[i - 2:i - 1] != ':' and text[i:i + 1] != ':':
                left = i; break                    # a field of a record
            if ch.isspace() and re.search(r'(?<![\w.])(?:if|while|match|return|in|else)$', text[max(0, i - 8):i - 1]):
                left = i; break
        i -= 1
    depth, j, right = 0, b, len(text)
    while j < len(text):
        ch = text[j]
        if ch in '([{':
            if ch == '{' and depth == 0 and not re.search(r'\bunsafe\s*$', text[:j]):
                right = j; break                   # the block of an `if`, `while` or `match`
            depth += 1
        elif ch in ')]}':
            if depth == 0:
                right = j; break
            depth -= 1
        elif depth == 0 and (ch in ';,' or text[j:j + 2] == '=>' or text[j:j + 2] in ('&&', '||') and binary(text, j)):
            right = j; break
        j += 1
    while left < a and text[left].isspace():
        left += 1
    while right > b and text[right - 1].isspace():
        right -= 1
    return left, right


def whole(text, a, b):
    """text[a:b] made to hold whole brackets: `f(x` grows to `f(x)`. (A copy and the translation are compared from both
    ends, and a bracket that both end in is taken for common.)"""
    for _ in range(64):
        n = sum((ch in '([{') - (ch in ')]}') for ch in text[a:b])
        if n > 0 and b < len(text):
            b += 1
        elif n < 0 and a > 0:
            a -= 1
        else:
            break
    return a, b


def code(line):
    return line.split('//')[0].rstrip()


def statement_start(lines, i):
    """The first line of the statement that holds line i: the one after a line ending in `;`, `{` or `}`."""
    while i > 0:
        j = i - 1
        while j >= 0 and not code(lines[j]).strip():
            j -= 1
        if j < 0 or code(lines[j]).endswith((';', '{', '}')):
            break
        i = j
    return i


def traps(src, a, b):
    """Copies of the translation that stop when the damaged piece src[a:b] is reached: (text, exact). The exact one
    stops just before the piece itself is worked out; the other one at the start of its statement, which may run
    although the piece does not (`ready && count > 3`). Not every copy compiles; the caller tries."""
    out = []
    text = mask(src)
    a, b = whole(text, a, b)
    if re.fullmatch(r'\s*[^;]*;\s*', text[a:b]):          # a whole statement was left out
        at = a + len(src[a:b]) - len(src[a:b].lstrip())
        out.append((src[:at] + TRAP + ' ' + src[at:], True))
    else:
        left, right = piece(text, a, b)
        part = src[left:right]
        if part.strip() and not re.match(r'\s*(?:move\s+)?\|', text[left:right]):      # a closure is made here and runs elsewhere
            out.append((src[:left] + '({ ' + TRAP + ' ' + part + ' })' + src[right:], True))
    lines = src.split('\n')
    s = statement_start(lines, src.count('\n', 0, a))
    if not re.match(r'^\s*(\}?\s*else\b|\.|\?|&&|\|\|)', lines[s]):
        pad = re.match(r'\s*', lines[s]).group()
        out.append(('\n'.join(lines[:s] + [pad + TRAP] + lines[s:]), False))
    return out


def drop(work, name):
    for f in (f'{name}.rs', f'lib{name}.a', f'lib{name}2.a', f'{name}_entry.c', f'drv_{name}', f'{name}.out'):
        (Path(work) / f).unlink(missing_ok=True)


def how_far(c, units, rec, src, work, a, b, sets):
    """Which inputs run the damaged piece src[a:b] of the translation. None if no trap could be placed."""
    probes = traps(src, a, b)
    memo = probes[0][0] if probes else ''
    if memo in c['reach']:
        return c['reach'][memo]
    res = None
    for n, (text, exact) in enumerate(probes):
        name = f'p{a}x{n}'
        try:
            exe, verdict, _ = real['build_candidate'](c['oracle'], units, rec, text, work, name)
            if verdict is not None:
                continue
            res = dict(inputs=0, counted=0, outside=0, first='', exact=exact)
            for label, s in sets:
                got = checker.run_driver(exe, s['file'], Path(work) / f'{name}.out', s['n'], timeout=180)
                res['inputs'] += sum(e != '~' for e in s['expected'])
                hit = sum(g == HIT and e != '~' for g, e in zip(got, s['expected']))
                res['outside'] += sum(g == HIT and e == '~' for g, e in zip(got, s['expected']))
                if hit and not res['counted']:
                    res['first'] = label
                res['counted'] += hit
            break
        except Exception:      # a transient fault of a tool: this piece stays unknown, the look goes on
            res = None
        finally:
            drop(work, name)
    c['reach'][memo] = res
    return res


def counted_only(sets, work):
    """The same inputs without those the C refuses, as one file."""
    from anvil import vectors
    vs, exp = [], []
    for _, s in sets:
        for v, e in zip(s['vs'], s['expected']):
            if e != '~':
                vs.append(v); exp.append(e)
    f = Path(work) / 'look-counted.bin'
    f.write_bytes(vectors.pack(vs))
    return dict(file=f, expected=exp, n=len(vs))


# ---- one stored result -----------------------------------------------------------
def look(env, key, st, reason, data, reach=True, every=False):
    src = env['blob']((data.get('result') or {}).get('rust') or data['cand']).decode()
    oracle = json.loads(env['blob'](data['oracle']))
    rec = env['recs'].get(key)
    r = data.get('result') or {}
    out = dict(key=key, stored=st, reason=reason, was=[r.get('killed'), r.get('mutants')], lines=src.count('\n') + 1,
               tier=rec['tier'] if rec else '?', world=bool(oracle['contract'].get('world')), copies=[])
    if rec is None:
        return dict(out, error='not in the census of this corpus')
    work = Path(tempfile.mkdtemp(prefix='w', dir=env['tmp']))
    c = local.ctx = dict(copies={}, sets={}, alive0=[], base=(0, 0), oracle=oracle, reach={})
    try:
        t = time.time()
        v = checker.check(oracle, env['units'], rec, src, work, mutants=env['mutants'])
        if not v.passed:
            return dict(out, error=f"this checker rejects the stored Rust at stage {v['stage']}", feedback=v['feedback'][:600])
        s = v['stats']
        out.update(strong=s['strong'], now=[s['killed'], s['mutants']], stats={k: s.get(k, 0) for k in ('tune', 'held', 'extra', 'shaped', 'fuzzed', 'equivalent', 'duplicate', 'unstable')})
        o = c['oracle']
        base = [('the stored inputs', dict(file=work / f'{x}.bin', expected=o[x + '_expected'], n=len(o[x]), vs=[bytes.fromhex(v) for v in o[x]])) for x in ('tune', 'held')]
        # The same walk through the extra inputs as check() makes, one copy at a time, to see which inputs rejected which copy.
        killed, tried = c['base']
        alive, fate, used = list(c['alive0']), {}, []
        for name, label in TIERS:
            if checker.strong(killed, tried, src) or not (alive or tried == 0):
                break
            more = c['sets'].get(name)
            if not more:
                continue
            used.append((label, more))
            left = []
            for k in alive:
                try:
                    exe, verdict, _ = real['build_candidate'](o, env['units'], rec, c['copies'][k]['text'], work, f'y{k}')
                    dead = verdict is None and bool(checker.compare(more['expected'], checker.run_driver(exe, more['file'], work / f'y{k}.out', more['n'], timeout=60))[1])
                finally:
                    drop(work, f'y{k}')
                if dead:
                    killed += 1; fate[k] = label
                else:
                    left.append(k)
            alive = left
        if killed != s['killed']:
            out['note'] = f"counted again here: {killed} rejected, the checker said {s['killed']} (a copy that hangs or a fuzzer run that found other inputs)"
        sets, only = base + used, None
        for k in sorted(c['copies']):
            m = c['copies'][k]
            line, a, b, before, after = edit(src, m['text'])
            e = dict(line=line + 1, before=before, after=after)
            if m['verdict'] is not None:
                e['fate'] = ('same program as ' + ('the translation' if m['verdict']['feedback'] == 'translation' else 'an earlier copy')) if m['verdict']['stage'] == 'same-code' else 'does not compile'
            else:
                e['fate'] = 'SURVIVED' if k in alive else 'rejected by ' + fate.get(k, 'the stored inputs')
                if reach and (k in alive or every):
                    e['reach'] = how_far(c, env['units'], rec, src, work, a, b, sets)
                if every and k not in alive and e.get('reach') and not e['reach']['counted']:
                    # Rejected, although no input that counts gets to the damage. Then the inputs that count cannot be what
                    # rejected it: run the copy on those alone.
                    only = only or counted_only(sets, work)
                    try:
                        exe, verdict, _ = real['build_candidate'](o, env['units'], rec, m['text'], work, f'z{k}')
                        dead = verdict is None and bool(checker.compare(only['expected'], checker.run_driver(exe, only['file'], work / f'z{k}.out', only['n'], timeout=180))[1])
                    finally:
                        drop(work, f'z{k}')
                    e['contradiction' if dead else 'spurious'] = True
                    if not dead:
                        e['fate'] = 'rejected only by hanging on inputs the C refuses'
            out['copies'].append(e)
        if every:
            out['spurious'] = sum(1 for e in out['copies'] if e.get('spurious'))
            out['strong_on_counted_inputs'] = bool(s['strong'] and checker.strong(s['killed'] - out['spurious'], s['mutants'], src))
        out['seconds'] = round(time.time() - t)
        return out
    except Exception as e:
        return dict(out, error=f'{type(e).__name__}: {e}'[:300])
    finally:
        local.ctx = None
        shutil.rmtree(work, ignore_errors=True)


def verdict_of(e):
    """How much the inputs run the damaged piece of a copy: never, rarely (under 1 input in 100), often, or unknown.
    When only the statement around it could be watched, "runs" says little about the piece itself: unknown."""
    r = e.get('reach')
    if r is None:
        return 'unknown'
    if not r['counted']:
        return 'never'
    return 'unknown' if not r['exact'] else 'rarely' if r['counted'] * 100 < r['inputs'] else 'often'


WORDS = dict(never='damaged part never run by any input', rarely='damaged part run by under 1 input in 100, same answer',
             often='damaged part run often, same answer', unknown='could not tell whether the damaged part runs')


def reach_text(e):
    r = e.get('reach')
    if 'reach' not in e:
        return ''
    if r is None:
        return ' · could not tell whether it runs'
    what = 'damaged part' if r['exact'] else 'statement around it'
    if not r['counted']:
        return f" · {what} never run by the {r['inputs']} inputs that count" + (f" ({r['outside']} inputs the C refuses do reach it)" if r['outside'] else '')
    return f" · {what} run by {r['counted']} of {r['inputs']} inputs" + (', same answer' if e['fate'] == 'SURVIVED' else '')


def show(o, everything=False):
    print(f"{o['key']}\nstored as: {o['stored']}  {o['reason']}")
    if 'error' in o:
        print('  ' + o['error'] + ('\n  ' + o['feedback'].replace('\n', '\n  ') if o.get('feedback') else ''))
        return
    s = o['stats']
    print(f"this checker: {'strong' if o['strong'] else 'WEAK'} · rejected {o['now'][0]} of {o['now'][1]} · same program {s['equivalent'] + s['duplicate']}"
          f" · inputs: {s['tune']} shown + {s['held']} hidden, {s['extra']} boundary, {s['shaped']} pointer shapes, {s['fuzzed']} from the fuzzer"
          f" · {o['lines']} lines · tier {o['tier']}{' · has a world' if o['world'] else ''} · {o.get('seconds', '?')} s")
    if o.get('note'):
        print('note: ' + o['note'])
    print()
    for e in o['copies']:
        if everything or e['fate'] == 'SURVIVED':
            print(f"{e['fate']}{reach_text(e)}\n    line {e['line']:>3}: {e['before'][:110]}\n          -> {e['after'][:110]}")
    if not any(e['fate'] == 'SURVIVED' for e in o['copies']):
        print('no damaged copy survived' if o['now'][1] else 'no damaged copy could be counted: every one was the same program or did not compile')


def summary(res, title):
    ok = [o for o in res if 'error' not in o]
    print(f"\n==== {title}: {len(res)} looked at")
    for o in res:
        if 'error' in o:
            print(f"  could not be judged: {o['key']}  {o['error']}")
    strong, weak = [o for o in ok if o['strong']], [o for o in ok if not o['strong']]
    print(f"this checker, today: strong {len(strong)} · weak {len(weak)} · not judged {len(res) - len(ok)} · with a world {sum(o['world'] for o in ok)} of {len(ok)}")
    for label, group in (('weak today', weak), ('strong today', strong)):
        if not group:
            continue
        surv = [e for o in group for e in o['copies'] if e['fate'] == 'SURVIVED']
        print(f"\n{label}: {len(group)} functions · {sum(o['now'][1] for o in group)} damaged copies counted · {len(surv)} survived")
        if label == 'weak today':
            print('  rejected K of N: ' + ', '.join(f'{k}: {v}' for k, v in collections.Counter(f"{o['now'][0]} of {o['now'][1]}" for o in group).most_common(10)))
        if not any('reach' in e for e in surv):
            continue
        kinds, n = collections.Counter(verdict_of(e) for e in surv), max(1, len(surv))
        for k in ('never', 'rarely', 'often', 'unknown'):
            print(f"  survived, {WORDS[k]:<56} {kinds[k]:5} ({100 * kinds[k] // n}%)")
        per = collections.Counter()
        for o in group:
            ks = {verdict_of(e) for e in o['copies'] if e['fate'] == 'SURVIVED'} - {'unknown'}
            per['no copy could be counted' if not o['now'][1] else 'no survivor, or none that could be looked at' if not ks
                else 'every survivor in code the inputs never or hardly run' if ks <= {'never', 'rarely'}
                else 'every survivor in code that runs often' if ks == {'often'} else 'both kinds'] += 1
        for k, v in per.most_common():
            print(f"  functions: {v:4}  {k}")
    looked = [(o, e) for o in ok for e in o['copies'] if e['fate'].startswith('rejected') and e.get('reach')]
    if looked:
        wrong = [(o, e) for o, e in looked if e.get('contradiction')]
        hung = [(o, e) for o, e in looked if e.get('spurious')]
        flip = [o for o in ok if o['strong'] and not o.get('strong_on_counted_inputs', True)]
        print(f"\nthe rejected copies, looked at too: {len(looked)}")
        print(f"  rejected by an input that counts, and such inputs get to the damage:  {len(looked) - len(wrong) - len(hung)}")
        print(f"  rejected only by hanging on inputs the C refuses:                     {len(hung)}   (the driver gives up after 12 hangs, or 5 in a row, and writes off every input that follows)")
        for o, e in hung:
            print(f"      {o['key']}  line {e['line']}: {e['before'][:80]}")
        print(f"  strong today, but not without those: {len(flip)}" + ''.join(f"\n      {o['key']}  {o['now'][0]} of {o['now'][1]}, {o['spurious']} of them only by hanging" for o in flip))
        print(f"  contradictions (rejected by inputs that never get to the damage; a fault of this tool): {len(wrong)}")
        for o, e in wrong:
            print(f"      WRONG  {o['key']}  line {e['line']}: {e['before'][:80]}")
        return not wrong
    return True


def main():
    p = argparse.ArgumentParser(description=' '.join(__doc__.split('\n')[:2]))
    p.add_argument('key', nargs='?', help='a function key, or part of one')
    p.add_argument('--all', action='store_true', help='list every copy, not only the survivors')
    p.add_argument('--state', help='state folder (default out/anvil/state)')
    p.add_argument('--sample', type=int, help='look at this many stored results and print a summary')
    p.add_argument('--newest', action='store_true', help='with --sample: the most recently stored ones, not a random draw')
    p.add_argument('--states', default='weak', help='with --sample: which states to draw from (default weak)')
    p.add_argument('--match', help='with --sample: only keys matching this pattern')
    p.add_argument('--keys', help='with --sample: only the keys listed in this file, one per line')
    p.add_argument('--seed', type=int, default=1); p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--json', help='write every detail to this file')
    p.add_argument('--no-reach', action='store_true', help='do not measure whether the inputs get to the damaged parts (faster)')
    p.add_argument('--rejected', '--self-check', dest='self_check', action='store_true',
                   help='also look at the rejected copies: was each one rejected by an input that counts? (slower; exit status 1 on a contradiction)')
    a = p.parse_args()
    if not a.key and not a.sample:
        sys.exit(__doc__)
    out = Path(os.environ.get('ANVIL_OUT', 'out/anvil'))
    state = Path(a.state) if a.state else out / os.environ.get('ANVIL_STATE', 'state')
    db = sqlite3.connect(f'file:{state / "anvil.sqlite"}?mode=ro', uri=True)
    cfg = {}
    try:
        cfg = json.loads((out / 'config.json').read_text())
    except (OSError, ValueError):
        pass
    corpus = out / 'corpus' / cfg.get('corpus', 'lab')
    if a.key:
        rows = db.execute('SELECT key,state,reason,data FROM items WHERE key=?', (a.key,)).fetchall() \
            or db.execute("SELECT key,state,reason,data FROM items WHERE key LIKE ? AND state IN ('weak','verified') ORDER BY key LIMIT 1", (f'%{a.key}%',)).fetchall()
        if not rows:
            sys.exit('no stored result matches ' + a.key)
    else:
        states = [s for s in a.states.split(',') if s]
        rows = db.execute(f"SELECT key,state,reason,data FROM items WHERE state IN ({','.join('?' * len(states))}) ORDER BY updated DESC, key", states).fetchall()
        only = set(Path(a.keys).read_text().split('\n')) if a.keys else None
        rows = [r for r in rows if (not a.match or re.search(a.match, r[0])) and (only is None or r[0] in only)]
        rows = rows[:a.sample] if a.newest else random.Random(a.seed).sample(rows, min(a.sample, len(rows)))
    base = '/tmp/opencode' if Path('/tmp/opencode').is_dir() else None       # the lab's scratch in RAM
    good = True
    with tempfile.TemporaryDirectory(prefix='anvil-look-', dir=os.environ.get('ANVIL_SCRATCH') or base) as tmp:
        env = dict(tmp=tmp, units=oracles.Units(corpus, Path(tmp) / 'objcache'), recs={f['key']: f for f in census.load(corpus)}, mutants=cfg.get('mutants', 8),
                   blob=lambda h: zstd.decompress((state / 'cas' / h[:2] / (h + '.zst')).read_bytes()))
        one = lambda r: look(env, r[0], r[1], r[2], json.loads(r[3]), reach=not a.no_reach, every=a.self_check)
        if a.key:
            res = [one(rows[0])]
            show(res[0], a.all or a.self_check)
        else:
            res = []
            with ThreadPoolExecutor(max(1, a.jobs)) as ex:
                for o in ex.map(one, rows):
                    res.append(o)
                    k = collections.Counter(verdict_of(e) for e in o.get('copies', []) if e['fate'] == 'SURVIVED' and 'reach' in e)
                    print(f"{len(res):4}  {o['key'][:76]:<76} " + (o['error'][:70] if 'error' in o else f"{'strong' if o['strong'] else 'WEAK  '} {o['now'][0]} of {o['now'][1]}"
                          + (f" · survivors: {k['never']} never run, {k['rarely']} rarely, {k['often']} often, {k['unknown']} unknown" if k else '')), flush=True)
            good = summary(res, ('the newest ' if a.newest else f'seed {a.seed}, ') + a.states + (f' matching {a.match}' if a.match else ''))
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1))
        print(f'\ndetails written to {a.json}')
    sys.exit(0 if good else 1)


if __name__ == '__main__':
    main()
