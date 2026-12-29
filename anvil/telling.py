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
