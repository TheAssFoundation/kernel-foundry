# SPDX-License-Identifier: GPL-2.0-only
"""A model names the values that tell a surviving damaged copy from the translation (A-WKIN1, tree 2a; owner, 29 December
2026: "Haiku writes the input, trial 200").

A result is weak when its tests could not tell it from damaged copies of itself. The tests are generated: boundaries,
the constants in the function's text, random values. What they lack is usually one particular value in one particular
place (a flag bit, a length just past a limit, an error number). The model is shown the C, the translation and the
copies still alive as differences, and answers with numbers and strings. It does not write the bytes of an input: the
generator that makes every other input builds new ones around the model's values, so they have the shape the contract
demands and the C answers each of them. Nothing the model says is believed; a value that tells nothing costs nothing.

The trial has a control arm: as many new inputs from the same generator without the model's values. Only what the
model's arm tells beyond the control is the model's doing."""
import difflib, hashlib, json, re
from . import vectors
from .check import _answered, _closure

SYSTEM = 'You find test values. Answer with one JSON object and nothing else.'
ASK = '''A C function from the Linux kernel was translated to Rust. The translation matches the C on thousands of generated inputs.
Below are damaged copies of the translation (one small edit each) that match on all of those inputs too: the inputs never
reach the edit, or never with values on which it matters. Find values that would make each damaged copy answer differently
from the translation.

Think about what the edited line needs: which argument or field must have which value (a flag bit set or clear, a length at,
below or above a limit, an index, an error number, a count of zero or one, two fields equal or unequal), and what the
earlier checks in the function demand so that the input gets that far.

## The C original ({where})
```c
{c}
```

## The translation
```rust
{rust}
```

## The damaged copies still alive (differences from the translation)
{diffs}

Answer with JSON only:
{{"values": [up to 40 integers (decimal or "0x.." strings) that arguments or fields should take], "strings": [up to 10 strings, if text matters], "why": "one sentence per copy"}}'''
N = 600      # inputs made around the values, per function


def diffs(src, alive, most=3):
    out = []
    for k, m in alive[:most]:
        d = [l for l in difflib.unified_diff(src.split('\n'), m.split('\n'), lineterm='', n=2)][2:]
        out.append(f'### copy {k}\n```diff\n' + '\n'.join(d)[:3000] + '\n```')
    return '\n'.join(out)


def parse(text):
    """(integers, strings) from the model's answer; ([], []) if it is no JSON."""
    m = re.search(r'\{.*\}', text or '', re.S)
    try:
        d = json.loads(m.group()) if m else {}
    except ValueError:
        d = {}
    ints = []
    for v in d.get('values') or []:
        try:
            x = int(v, 0) if isinstance(v, str) else int(v)
        except (ValueError, TypeError):
            continue
        ints.append(x & (2 ** 64 - 1))
    strs = [s for s in d.get('strings') or [] if isinstance(s, str) and 0 < len(s) <= 64 and '"' not in s and '\\' not in s and '\n' not in s]
    return ints[:40], strs[:10], str(d.get('why') or '')[:600]


def as_text(ints, strs):
    """The values in the form the generator reads constants from a function's text."""
    return ' '.join(hex(x) for x in ints) + ' ' + ' '.join(f'"{s}"' for s in strs)


def inputs(oracle, rec, text, label, n=N):
    vs, _ = vectors.make(oracle['contract'], text, rec['key'] + ':' + label, tune=n, held=0)
    seen = set(oracle['tune']) | set(oracle['held'])
    return [v for v in vs if v.hex() not in seen]


def told(provider, model, original, note):
    """The tier for check(last=...): asks the model once about the copies still alive."""
    def told(oracle, units, rec, src, work, alive):
        if not alive:
            return None
        prompt = ASK.format(where=f"{rec['file']}:{rec['line']}", c=original[:40000], rust=src[:40000], diffs=diffs(src, alive))
        meta = dict(key=rec['key'], attempt=1, work=str(work), research=False, lookup=False, system=SYSTEM)
        text = provider.ask(prompt, model, meta)
        ints, strs, why = parse(text)
        note.update(asked=True, values=ints, strings=strs, why=why, prompt_chars=len(prompt), served_by=meta.get('served_by') or model, tokens=meta.get('tokens'))
        if not ints and not strs:
            return None
        return _answered(inputs(oracle, rec, as_text(ints, strs), 'told'), _closure(oracle, units, rec, work), work)
    return told


def control(note):
    """The same number of new inputs from the same generator, without the model."""
    def control(oracle, units, rec, src, work, alive):
        if not alive:
            return None
        note.update(asked=False)
        return _answered(inputs(oracle, rec, src, 'told-control'), _closure(oracle, units, rec, work), work)
    return control


# ---- A-WKIN2: the model writes whole inputs ---------------------------------------
# A-WKIN1 let the model name values and the generator place them: 0 of 189 surviving copies were told, as in the control.
# A value is of no use when the input ends at an early return three checks before the edited line. Here the model sees
# one input in words (written.py) and says which named parts to set to what: the whole path to the edited line.
ASK2 = '''A C function from the Linux kernel was translated to Rust. The translation matches the C on thousands of generated inputs.
Below are damaged copies of the translation (one small edit each) that match on all of those inputs too: the inputs never
reach the edit, or never with values on which it matters. Write test inputs that make each damaged copy answer differently
from the translation.

An input is the state the function is called in: its integer arguments (`arg NAME`), the named fields of the objects behind
its pointers (`OBJECT.field`), pointers that may be NULL, and what the functions it calls return, in the order they are
called (`return 0`, `return 1`, ...). You change an input by setting named parts. Work out, from the C, every condition
on the way to the edited line (earlier checks that return, flags that must be set, a lock that must be free, a callee that
must return 0 or an error) and set all of them in the same input.

## The C original ({where})
```c
{c}
```

## The translation
```rust
{rust}
```

## The damaged copies still alive (differences from the translation)
{diffs}

## One test input as it is now (parts that are 0 are not listed)
```
{shown}
```

## Every name you may set
{names}

Answer with JSON only:
{{"inputs": [{{"set": {{"NAME": value, ...}}, "why": "which copy and which path"}}, ... up to 12 inputs]}}
A value is an integer (or a "0x.." string), null for a pointer that should be NULL, a string for text, a hex string for bytes.
Calls are not named: `return 0` is what the first call made returns, `return 1` the second, whichever functions they are.
A call that returns a number gets that number (0, 1, or a negative error such as -12). A call that returns a pointer returns
its object unless you set its `return K` to null (no object) or to "ERR 12" (an error pointer).
Use only names from the list; you cannot create objects or name them yourself.'''
BASES = 12      # stored inputs every written input is laid over


def parse2(text):
    """[{name: value}] from the model's answer; [] if it is no JSON of that form."""
    m = re.search(r'\{.*\}', text or '', re.S)
    try:
        d = json.loads(m.group()) if m else {}
    except ValueError:
        return []
    return [x['set'] for x in (d.get('inputs') or []) if isinstance(x, dict) and isinstance(x.get('set'), dict) and x['set']][:12]


def bases(oracle, n=BASES):
    """Stored inputs the C accepted, one of every answer in turn, those that made the C call something first."""
    by = {}
    for label in ('tune', 'held'):
        for v, e in zip(oracle[label], oracle[label + '_expected']):
            if e != '~':
                by.setdefault(e, []).append(v)
    order = sorted(by, key=lambda e: (' calls=0:' in e, -len(by[e]), e))
    return [bytes.fromhex(by[e][0]) for e in order[:n]]


def laid(c, base, sets):
    """Every set of the model laid over every base input; (inputs, names refused)."""
    from . import written
    out, bad = {}, set()
    for s in sets:
        for b in base:
            v, no = written.edit(c, b, s)
            bad |= set(no)
            if len(no) < len(s):
                out.setdefault(v)
    return [v for v in out if v not in set(base)], sorted(bad)


def wrote(provider, model, original, note):
    """The tier for check(last=...): asks the model once for whole inputs against the copies still alive."""
    def wrote(oracle, units, rec, src, work, alive):
        from . import written
        c = oracle['contract']
        base = bases(oracle) if c.get('world') else []
        if not alive or not base:
            return None
        allowed = written.names(c, base[0])
        prompt = ASK2.format(where=f"{rec['file']}:{rec['line']}", c=original[:40000], rust=src[:40000], diffs=diffs(src, alive),
                             shown=written.describe(c, base[0])[:6000], names=', '.join(f'`{x}`' for x in allowed)[:12000])
        meta = dict(key=rec['key'], attempt=1, work=str(work), research=False, lookup=False, system='You write test inputs. Answer with one JSON object and nothing else.')
        sets = parse2(provider.ask(prompt, model, meta))
        vs, bad = laid(c, base, sets)
        note.update(asked=True, sets=len(sets), made=len(vs), refused_names=bad[:20], prompt_chars=len(prompt), served_by=meta.get('served_by') or model, tokens=meta.get('tokens'), wrote=sets[:12])
        if not vs:
            return None
        return _answered(vs, _closure(oracle, units, rec, work), work)
    return wrote


def control2(note, seed='c2'):
    """As many sets as a model may write, made without one: one to three named integers at 0, 1, 2 or all ones, a pointer
    at NULL, a call that fails. Laid over the same base inputs."""
    def control2(oracle, units, rec, src, work, alive):
        import random
        from . import written
        c = oracle['contract']
        base = bases(oracle) if c.get('world') else []
        if not alive or not base:
            return None
        rng, ps, sets = random.Random(rec['key'] + seed), [p for p in written.parts(c, base[0]) if p[1] in ('int', 'null', 'answer')], []
        for _ in range(12):
            s = {}
            for name, kind, b in rng.sample(ps, min(len(ps), rng.randint(1, 3))):
                s[name] = None if kind == 'null' else rng.choice((0, -12, -22, 1)) if kind == 'answer' else rng.choice((0, 1, 2, (1 << 8 * len(b)) - 1))
            sets.append(s)
        vs, _ = laid(c, base, sets)
        note.update(asked=False, sets=len(sets), made=len(vs))
        return _answered(vs, _closure(oracle, units, rec, work), work) if vs else None
    return control2
