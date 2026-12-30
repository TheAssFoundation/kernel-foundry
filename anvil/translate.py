# SPDX-License-Identifier: GPL-2.0-only
"""Ask a model for one whole function and read its answer forgivingly.

The request always contains a complete function and its complete
dependencies; the answer is always a complete replacement. There is no patch
format and no partial edit: a repair is the previous whole answer plus the
reason it was rejected, and the reply is again a whole function.

Nothing a model writes can stop the engine. A reply without usable code is
simply a failed attempt."""
import json, os, re, time, urllib.request, urllib.error
from pathlib import Path
from . import contract as contracts
from .engine import Transient, Limited, Infra
from .proc import run

PROMPT_VERSION = 9      # 9 (0.6.7): the cleanup functions behind guard() and __free() are shown, helpers nine calls deep, the fact card
LIMIT = 380_000      # characters of one request: about two thirds of the smallest model's window, the rest is for looking things up and the answer
SYSTEM = 'You translate Linux kernel C functions to Rust. Reply only with the code requested.'

RULES = '''You are translating ONE complete Linux kernel function from C to Rust. The result is compiled and run against the original C on thousands of inputs, including hidden ones, and must match bit for bit.

Rules:
1. Reply with exactly one ```rust code block containing the complete translation. No explanation.
2. The code is `no_std`: use only `core`. No `std`, no `alloc`, no external crates, no `#![...]` crate attributes, no panic handler.
3. The exported function must have exactly this signature (C ABI):
{signature}
4. Translate the whole function: every branch, every loop, every early return. Do not simplify, "fix" or modernise behaviour, even if the C looks odd.
5. C integer semantics must be kept exactly. Unsigned arithmetic wraps: use wrapping_add / wrapping_sub / wrapping_mul / wrapping_neg / wrapping_shl where a value can overflow. The kernel is built with -fno-strict-overflow, so signed arithmetic wraps too. The Rust build has overflow checks ON: an overflow panic is a failure. Keep every implicit conversion: `char` is UNSIGNED 8-bit in the kernel, `int` is i32, `long` and `size_t` are 64-bit, comparisons and arithmetic on mixed types promote exactly as in C.
6. BUG(), BUG_ON(cond) and panic() become `panic!()`. WARN*/pr_*/printk produce no code, but keep the value of the condition if it is used.
7. Helper functions shown as "static helpers" must be translated too, as private Rust functions in the same code block. {extern_rule}
8. Use raw pointers only at the boundary; index/offset with `.add()`, never create a slice longer than the stated buffer. Never read past a NUL terminator of a C string.
{pointer_notes}'''


def pointer_notes(c):
    notes = []
    for p in c['params']:
        if p['role'] == 'rec':
            notes.append(record_note(c, p))
            continue
        if p['role'] != 'buf':
            continue
        if p['len'] == 'cstr':
            notes.append(f"- `{p['name']}`: NUL-terminated C string" + ('' if p['const'] else ' in a writable buffer with room for the result'))
        elif 'by' in p['len']:
            by = c['params'][p['len']['by']]['name']
            unit = 'bytes' if p['elem'] == 1 else f"elements of {p['elem']} bytes"
            notes.append(f"- `{p['name']}`: buffer of `{by}` {unit}" + (' (read-only)' if p['const'] else ' (writable)'))
        else:
            notes.append(f"- `{p['name']}`: pointer to one {'read-only ' if p['const'] else ''}value of {p['elem'] * 8} bits")
    if c['ret']['kind'] == 'ptr':
        notes.append('- the returned pointer is NULL or points into one of the argument buffers or records; cast it to `*mut u8`')
    if any(p['role'] == 'rec' and p['ptrs'] for p in c['params']):
        notes.append('- some inputs also have NULL in one of these pointer fields, or an object that leads to a second one of its kind: keep every NULL check and loop the C has')
    return ('Pointer arguments:\n' + '\n'.join(notes)) if notes else ''


def _rs(a):
    return ('bool' if a.get('bool') else ('i' if a['signed'] else 'u') + str(a['bits'])) if a['kind'] == 'int' else '*mut u8'


def _rust_stub(s):
    r = s['ret']
    ret = '' if r['kind'] == 'void' else ' -> ' + (_rs(dict(r, kind='int')) if r['kind'] == 'int' else 'Pair' if r['kind'] == 'pair' else '*mut u8')
    return ', '.join([f'a{i}: {_rs(a)}' for i, a in enumerate(s['args'])] + (['...'] if s.get('variadic') and s['args'] else [])) + ')' + (' -> !' if s.get('stops') else ret)


def world_notes(oracle, ctx):
    """What surrounds the function: objects behind its pointers, kernel variables, functions of other files."""
    c, w = oracle['contract'], oracle['contract']['world']
    text = ' '.join([ctx['pre'], ctx['deps']])
    named = lambda n: re.search(r'\b' + re.escape(n) + r'\b', text) is not None
    L = ['## The world around it', 'The function runs with the kernel objects and variables below. After every call all of their memory is compared with what the C left there, '
         'and so is the list of calls it made. So write exactly the fields the C writes, make exactly the calls the C makes, in the same order and with the same arguments, '
         'and store before a call what the C stores before it.']
    for p in c['params']:
        if p['role'] == 'node':
            n = w['nodes'][p['node']]
            L.append(f"- `{p['name']}` points to " + (f"the member `{p['member']}` (byte {p['at']}) inside " if 'member' in p else '') + (f"one `{n['cname']}` ({n['size']} bytes)" if 'row' not in n else f"{n['row']} `{n['cname']}` in a row ({n['size'] // n['row']} bytes each)") + ('; read-only' if p['const'] else ''))
        elif p['role'] == 'fn':
            f = w['fns'][p['fn']]
            L.append(f"- `{p['name']}` is a function pointer: `core::mem::transmute` it to `unsafe extern \"C\" fn({_rust_stub(f)}` to call it")
        elif p.get('half'):
            L.append(f"- `{p['name']}` holds the {'first' if p['half'] == 'lo' else 'last'} 8 bytes of the C argument `{p['name'][:-3]}` (`{p['byvalue']}`, passed by value in two registers)")
        elif p.get('byvalue'):
            L.append(f"- `{p['name']}` is the C type `{p['byvalue']}` passed by value; here it is its {p['bits']} bits")
    if c.get('ret_byvalue'):
        L.append(f"- the result is the C type `{c['ret_byvalue']}`; return its {c['ret']['bits']} bits")
    roomy = [n for n in w['nodes'] if n.get('room')]
    if roomy:
        L.append(f"Every object the test makes has {roomy[0]['lead']} more bytes before it and {roomy[0]['room']} behind it, because the C reaches outside the type shown "
                 '(an array behind a structure, a structure that contains the one pointed at). They are zero in most inputs and hold arbitrary values in the others; '
                 'they are compared after the call like the object itself. Read and write there exactly where the C does (`p.sub(n)`, `p.add(n)` with the byte offsets of the C layout).')
    if c.get('facts'):
        L.append(f"In these tests {c['facts']} of the functions of other files answer only what their own code can return (the facts below say what that is for each).")
    if c.get('real'):
        L.append('The objects hold bytes recorded in a running kernel at real calls of this function. A pointer field not listed here may hold a kernel address that is no memory in the test: '
                 'follow only the pointers the C follows.')
    L.append('Any pointer field may be NULL in some inputs. Reach a field at its byte offset (listed under "Where the fields used here sit", or from the C declaration), '
             'for example `(p.add(24) as *mut u32).read()` with `p: *mut u8`; there is no need to declare whole structs. Access `volatile` and `READ_ONCE`/`WRITE_ONCE` fields with '
             '`read_volatile`/`write_volatile`. Nothing guarantees alignment beyond C\'s, and no Rust reference may be formed to memory that a call can change.')
    ext = []
    for g in w['globals']:
        n = w['nodes'][g['node']]
        if g['quiet'] or not (named(g['sym'].split('.')[-1] if g['local'] else g['sym'])):
            continue
        rust = g['sym'] if not g['local'] else g['sym'].replace('.', '_')
        link = f'#[link_name = "{g["sym"]}"] ' if g['local'] else ''
        hot = n['hot']
        t = f"{'i' if hot[0]['signed'] else 'u'}{hot[0]['bits']}" if len(hot) == 1 and hot[0]['kind'] == 'int' and hot[0]['bits'] // 8 == n['size'] else '*mut u8' if n['size'] == 8 and n['ptrs'] else f"[u8; {n['size']}]"
        ext.append(f"    {link}static mut {rust}: {t};    // C: {g['ctype']}" + (' (a static variable inside the function)' if g['local'] else ''))
    for k in w['consts']:
        if named(k['sym'].split('.')[-1]) and k['sym'] != c['name']:
            if k.get('fn'):
                ext.append(f"    fn {k['sym']}();    // a function of this file: here only for its address")
            else:
                rust, link = k['sym'].replace('.', '_'), f'#[link_name = "{k["sym"]}"] ' if '.' in k['sym'] else ''
                ext.append(f"    {link}static {rust}: [u8; {k['size']}];    // constant data of this file; use it through its address")
    for s in w['stubs']:
        if not s.get('quiet') and named(s['name']):
            ext.append(f"    fn {s['name']}({_rust_stub(s)};")
    if any('-> Pair;' in e for e in ext):
        L.append('`Pair` is the C struct of two 8-byte fields these functions return (such as `struct timespec64`): define it as `#[repr(C)] struct Pair { a: i64, b: i64 }`.')
    if any(a.get('empty') for s in w['stubs'] for a in s['args']):
        L.append('Pointers to structs without contents (such as `struct lock_class_key`) are not compared: pass null.')
    if re.search(r'_RET_IP_|_THIS_IP_|__builtin_return_address', text):
        L.append('Where the C uses a return address (`__builtin_return_address(0)`, `_RET_IP_`), use the address of your own function: every code address counts as the same.')
    own = [e for e in ctx['externs'] if e in set(callable_now(oracle)) and not any(s['name'] == e for s in w['stubs'])]
    if ext:
        L.append('Declare what you use of these exactly so (an `extern "C"` block; pointers may have any pointee type):\n```rust\nextern "C" {\n' + '\n'.join(ext) + '\n}\n```')
        L.append('Take addresses with `core::ptr::addr_of_mut!`. ' + ('Pass text constants as `c"...".as_ptr()`. ' if '*const c_char' in text or 'char *' in text else '')
                 + 'Local structs whose address goes to a call start zeroed, as in C (the kernel zeroes locals), and must have the C size and layout.')
    if own:
        L.append('Also available, with the C signatures shown in the declarations: ' + ', '.join(own) + '.')
    asm = [a for a in w['asm'] if named(a)]
    if asm:
        L.append('Called from inline assembly in the C, with registers of their own: ' + ', '.join(f'`{a}`' for a in asm) + '. '
                 + ('`preempt_schedule_thunk` and `preempt_schedule_notrace_thunk` take and return nothing and may be declared `fn name();` and called like any function. ' if any('thunk' in a for a in asm) else '')
                 + 'Reproduce the others with `core::arch::asm!` and the same registers (`"call {f}", f = sym name`), or do what they do directly if it is only a count of bits or a copy.')
    L.append('Messages (printk, dev_warn, WARN texts, rate limits for them) are left out, but a function called to compute one of their arguments is still called. '
             'Static keys are ordinary integer variables here (`atomic_t enabled` at offset 0; no code patching): `static_branch_likely/unlikely(&key)` reads the variable '
             'and is true when it is above 0, whatever DEFINE_STATIC_KEY_FALSE/TRUE says, and it varies between inputs like any other variable. A `static_call` is never patched. `cli`, `sti`, `hlt`, `rdmsr`, `wrmsr`, `cpuid`, `rdtsc`, `in`, `out`, `mov cr` and the like are recorded like calls: '
             'issue the same instruction with `core::arch::asm!`, without the options `nomem`, `readonly` or `pure`, so that memory is written before or after it exactly as in C. This kernel is built for one processor: per-CPU variables are ordinary variables and spinlocks are empty.')
    return '\n'.join(L)


def record_note(c, p):
    """The exact C layout of one record argument, so the Rust side can declare it without guessing."""
    if p.get('opaque'):
        return f"- `{p['name']}`: pointer to `{p['cname']}`, whose contents are not visible here. Never read or write through it; only pass it on or compare it."
    if p['tname'].startswith('*'):
        s = p['ptrs'][0]
        return f"- `{p['name']}`: pointer to one pointer ({'read-only' if p['const'] else 'writable'}); on entry it {_mode(c, s)}"
    L = [f"- `{p['name']}`: pointer to one {'read-only ' if p['const'] else ''}`{p['cname']}` of {p['size']} bytes. Declare `#[repr(C)] struct {p['tname']}` (and any nested "
         f"struct) so that every field sits at exactly these byte offsets; write only the fields the C writes:"]
    rows = []
    for l in p['leaves']:
        if l['kind'] == 'int':
            rows.append((l['off'], f"    offset {l['off']}: `{l['path']}` {'bool' if l.get('bool') else ('i' if l['signed'] else 'u') + str(l['bits'])}"))
        elif l['kind'] == 'bits':
            rows.append((l['bit'] // 8, f"    bit-field `{l['path']}`: {l['width']} bit(s) starting at bit {l['bit'] % 8} of byte {l['bit'] // 8} ({'signed' if l['signed'] else 'unsigned'})"))
        else:
            rows.append((l['off'], f"    offset {l['off']}: `{l['path']}` {l['size']} bytes (array, union or other plain data)"))
    for s in p['ptrs']:
        rows.append((s['off'], f"    offset {s['off']}: `{s['path']}` pointer; on entry it {_mode(c, s, p)}"))
    rows.sort(key=lambda r: r[0])       # every field (0.6.0; 60 until then, the rest was "see the C declaration")
    return '\n'.join(L + [r[1] for r in rows])


def _mode(c, s, p=None):
    if p and any(s['off'] in (at, at + 8) for at in p.get('lists', [])):
        return 'belongs to a circular doubly linked list headed here: empty (pointing back to offset %d) or with further `list_head` entries' % s['at']
    if s['mode'] == 'self':
        return 'points back into this same record (offset %d), like an empty list' % s['at']
    if s['mode'] == 'peer':
        return 'points to the record passed as `%s`' % c['params'][s['peer']]['name']
    if s['mode'] == 'kid':
        k = s['kid']
        return {'str': 'points to a NUL-terminated string', 'blob': f"points to {k['size']} bytes of plain data",
                'rec': f"points to one separate object of {k['size']} bytes"}[k['kind']]
    return 'is NULL'


RESEARCH = '''## Research is allowed for this attempt
Other translators failed on this function. Before you answer you may search the web and fetch pages, as many as you need: the documentation and source of Linux {kernel} (docs.kernel.org, a source browser), the Rust reference for `core`, compiler behaviour. Look up what you are not sure of instead of trusting memory: this kernel may be newer than what you remember. Everything given above (the preprocessed source, the declarations, the byte offsets) is exact for this build and wins over anything a page says. Your final message must still be exactly one ```rust block with the complete translation and nothing else.'''


def callable_now(oracle):
    """Kernel functions the translation may really call: those that exist as functions in the link the original was
    measured in. A function the C calls but the compiler folded into it is not among them, although its unit is linked:
    calling it would pull in a copy whose own needs nobody resolved (0.5.5; before, the prompt offered such functions)."""
    names = oracle.get('callable', [])
    live = oracle.get('live')
    return [n for n in names if n in live] if live else list(names)


def folded(oracle, names, units_symbols):
    """Of `names` (symbols a translation refers to): kernel functions of the linked units that do not exist as functions
    in this link. Empty when the oracle does not say what stayed alive."""
    live = oracle.get('live')
    if not live:
        return []
    w = oracle['contract'].get('world') or {}
    world = {x['sym'] for x in (*w.get('globals', []), *w.get('consts', []))} | {s['name'] for s in w.get('stubs', [])} | set(w.get('asm', []))
    return sorted(n for n in names if n not in live and n not in world and any(o in oracle['units'] for o in units_symbols.get(n, [])))


LOOKUP = '''## A folder of facts you can look things up in
Your working folder holds everything this build knows about the function. Use Read, Grep and Glob there whenever you are not certain: a guess is what made earlier translations fail, a look costs nothing.
{listing}
Look first, then answer. Your final message must be exactly one ```rust block with the complete translation and nothing else.'''


def facts(brief, related, earlier):
    """The optional sections of a request, most useful first: [(title, text)]. `brief` is check.brief's result,
    `related` [(name, key, rust)] of verified functions this one uses, `earlier` the checker's words to earlier answers."""
    out = []
    if brief and brief.get('examples'):
        ex = brief['examples']
        out.append(('examples', f"## What the C original answers ({len(ex)} of the {brief.get('total', len(ex))} visible test inputs)\n"
                    'Each block is one input run through the compiled C: what went in, what came back, the memory afterwards'
                    ' and the calls it made. Your Rust must give exactly this on these and on the hidden inputs. Use them to check your reading of every branch.\n```\n'
                    + '\n\n'.join(f'input {i + 1}:\n' + e for i, e in enumerate(ex)) + '\n```'))
    if earlier:
        out.append(('earlier', '## What the checker said to earlier answers for this function\nEvery one of these was a wrong answer. Do not repeat any of them, and do not '
                    'trade one for another (an answer that fixes the last complaint by bringing back an older one is refused again).\n'
                    + '\n'.join(f'{i + 1}. ' + e.strip().replace('\n', '\n   ') for i, e in enumerate(earlier))))
    if related:
        out.append(('related', '## Rust already accepted for functions this one uses\nEach of these matched its C original on thousands of inputs, tested on its own (so its '
                    'signature is the one of its own test). Reuse the logic; do not call them, write what you need as private functions in your answer.\n'
                    + '\n'.join(f'### `{n}` ({k})\n```rust\n{code.strip()}\n```' for n, k, code in related)))
    if brief and brief.get('asm'):
        out.append(('asm', '## The C original as compiled for these tests (x86-64, Intel syntax)\nThis is exact for this build: field offsets, integer widths, the order of '
                    'stores and calls, which branches the compiler removed. Where your reading of the C source and this disagree, this is what runs.\n```asm\n' + brief['asm'] + '\n```'))
    return out


def dossier(folder, rec, original, ctx, unit_text, notes, brief=None, related=(), earlier=(), card=''):
    """Write the folder a translator may search (Read, Grep, Glob; the client confines them to it). Returns its listing for
    the request. Everything in it comes from the build or from Anvil's own store; `ctx` is context.gather with no limits."""
    d = Path(folder)
    rows = []

    def put(name, text, what):
        if text:
            p = d / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text) if isinstance(text, str) else p.write_bytes(text)
            rows.append(f'- `{name}` ({p.stat().st_size // 1024 + 1} KB): {what}')

    put('function.c', (original + '\n\n/* ---- after preprocessing ---- */\n' if original else '') + ctx['pre'], 'the function as written and as the compiler saw it')
    put('declarations.c', ctx['deps'], 'every struct, union, enum, typedef, variable, prototype and static helper it refers to, complete, none cut')
    put('layout.txt', notes, 'byte offsets of every field of the record arguments, and the kernel objects and variables around the function')
    put('facts.txt', card, 'what the function does that its signature does not say (may it sleep, locks, what each returned value means, lines that are easy to get wrong), each with the line that proves it')
    put('unit.i', unit_text, 'the whole source file after preprocessing (large: Grep it for a name, then Read around the line)')
    if brief:
        put('compiled.s', brief.get('asm'), 'the C original as compiled for the tests')
        put('examples.txt', '\n\n'.join(f'input {i + 1}:\n' + e for i, e in enumerate(brief.get('examples', []))), 'inputs with what the C original answers')
    put('refusals.txt', '\n\n'.join(f'{i + 1}. {e}' for i, e in enumerate(earlier)), 'what the checker said to every earlier answer')
    for n, k, code in related:
        put(f'accepted/{n}.rs', f'// {k}\n' + code, 'accepted Rust of a function this one uses')
    rows = [r for r in rows if 'accepted/' not in r] + ([f'- `accepted/*.rs` ({len(related)} files): Rust already accepted for functions this one uses, one file per function'] if related else [])
    return '\n'.join(rows)


def build_prompt(rec, oracle, ctx, original, previous=None, feedback=None, research=None, brief=None, related=(), earlier=(), listing='', card=''):
    c = oracle['contract']
    callable_ = [e for e in ctx['externs'] if e in set(callable_now(oracle))]
    extern_rule = 'Functions and variables of the kernel that you may use are listed under "The world around it"; call nothing else.' if c.get('world') else ('You may call these kernel functions through an `extern "C"` block: ' + ', '.join(callable_) + '. Call nothing else.') if callable_ \
        else 'Call no external functions: write everything inline.'
    parts = [RULES.format(signature=contracts.rust_signature(c), extern_rule=extern_rule, pointer_notes=pointer_notes(c)).strip()]
    if original:
        parts.append(f"## The function as written ({rec['file']}:{rec['line']})\n```c\n{original}\n```")
    parts.append('## The same function after preprocessing (exactly what the compiler saw; macros are expanded here)\n```c\n' + ctx['pre'] + '\n```')
    if ctx['deps']:
        label = 'Declarations it depends on' + (' (static helpers to translate: ' + ', '.join(ctx['helpers']) + ')' if ctx['helpers'] else '')
        parts.append(f'## {label}\n```c\n{ctx["deps"]}\n```')
    if ctx.get('fields'):
        parts.append('## Where the fields used here sit (byte offsets inside their own struct, from the compiler; do not guess or search for others)\n' + '\n'.join(
            f'- `{t}`: ' + ', '.join(f'`{n}` {a}' + (f' (bit {b})' if b else '') for n, (a, b) in m.items()) for t, m in sorted(ctx['fields'].items())))
    if c.get('world'):
        parts.append(world_notes(oracle, ctx))
    if card:      # facts.py: the function's card, every line with its proof (0.6.7)
        parts.append(card)
    tail = []
    if research:
        tail.append(RESEARCH.format(kernel=research.get('kernel') or 'of this build'))
    if listing:
        tail.append(LOOKUP.format(listing=listing))
    if previous:
        tail.append('## Your previous translation\n```rust\n' + previous.strip() + '\n```')
        tail.append('## Why it was rejected\n' + (feedback or 'It did not match the C original.') +
                    '\n\nReply with the complete corrected translation (the whole function again, not a patch).')
    # The facts, most useful first, as long as the request stays inside LIMIT; what does not fit is in the folder.
    room = LIMIT - sum(len(p) + 2 for p in parts + tail)
    for _, text in facts(brief, related, earlier):
        if len(text) + 2 <= room:
            parts.append(text)
            room -= len(text) + 2
    return '\n\n'.join(parts + tail) + '\n'


FENCE = re.compile(r'```[ \t]*([A-Za-z0-9_+-]*)[ \t]*\n(.*?)```', re.S)


def extract_rust(reply, name):
    """Find the translation in a model reply. Accepts fenced code in any style, or bare code. Returns '' if there is none."""
    blocks = FENCE.findall(reply or '')
    rust = [b for lang, b in blocks if lang.lower() in ('rust', 'rs', '')]
    with_fn = [b for b in rust if re.search(r'\bfn\s+(?:r#)?' + re.escape(name) + r'\b', b)]
    if with_fn:
        return max(with_fn, key=len).strip() + '\n'
    if rust:
        joined = '\n'.join(rust)
        if re.search(r'\bfn\s+(?:r#)?' + re.escape(name) + r'\b', joined):
            return joined.strip() + '\n'
    # an unterminated fence or no fence at all
    m = re.search(r'```[ \t]*(?:rust|rs)?[ \t]*\n(.*)$', reply or '', re.S)
    body = m.group(1) if m else (reply or '')
    if re.search(r'\bfn\s+(?:r#)?' + re.escape(name) + r'\s*\(', body):
        start = min([i for i in (body.find('#[no_mangle]'), body.find('use core'), body.find('extern "C"'), body.find('pub unsafe'), body.find('const '), body.find('fn '), body.find('#[inline')) if i >= 0] or [0])
        return body[start:].replace('```', '').strip() + '\n'
    return ''


# ---- providers ----------------------------------------------------------------
class Replay:
    """Recorded answers: DIR/<function>[.N].rs, where N is the attempt number (1 = first). Used for tests and for
    translations written by a person or an earlier session."""

    def __init__(self, folder, **_):
        self.folder = Path(folder)

    def ask(self, prompt, model, meta):
        path, _, fn = meta['key'].partition('::')
        base = re.sub(r'[^A-Za-z0-9_.@-]', '_', fn)
        # an exported tree (DIR/<source path>/<function>.rs) or a flat folder
        for p in (self.folder / path / f"{base}.{meta['attempt']}.rs", self.folder / path / f'{base}.rs',
                  self.folder / f"{base}.{meta['attempt']}.rs", self.folder / f'{base}.rs'):
            if p.exists():
                return '```rust\n' + p.read_text() + '\n```'
        return 'I have no recorded translation for this function.'


class Ollama:
    def __init__(self, url='http://127.0.0.1:11434', timeout=600, **_):
        self.url, self.timeout = url, timeout

    def ask(self, prompt, model, meta):
        body = json.dumps(dict(model=model, prompt=prompt, stream=False, options=dict(temperature=0.2 + 0.15 * (meta['attempt'] - 1), num_ctx=16384))).encode()
        req = urllib.request.Request(self.url + '/api/generate', data=body, headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read()).get('response', '')
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise Infra('provider:ollama', f'model {model} is not installed in Ollama') from e
            raise Transient(f'ollama http {e.code}') from e
        except (urllib.error.URLError, ConnectionError) as e:
            raise Infra('provider:ollama', f'Ollama is not answering at {self.url}: {e}') from e
        except TimeoutError as e:
            raise Transient('ollama timed out') from e
        except ValueError as e:
            raise Transient('ollama returned unreadable JSON') from e


def _client_env(exe):
    keep = ('HOME', 'USER', 'LOGNAME', 'LANG', 'LC_ALL', 'XDG_RUNTIME_DIR', 'DBUS_SESSION_BUS_ADDRESS', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_STATE_HOME')
    env = {k: os.environ[k] for k in keep if k in os.environ}
    # No API keys or provider overrides are passed on: only the signed-in plan is used.
    env.update(PATH=str(Path(exe).parent) + ':/usr/local/bin:/usr/bin:/bin', TERM='dumb', NO_COLOR='1', DISABLE_AUTOUPDATER='1')
    return env


def _find(name, configured=''):
    home = Path.home()
    for p in [configured, home / '.local/bin' / name, home / '.npm-global/bin' / name, home / '.bun/bin' / name, Path('/usr/bin') / name, Path('/usr/local/bin') / name]:
        if p and Path(p).is_file() and os.access(p, os.X_OK):
            return str(p)
    raise Infra('provider:' + name, f'the {name} command line client is not installed where Anvil looks for it')


RESET = re.compile(r'resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?', re.I)


def _limit_until(text, now):
    """Best effort: when does the allowance come back? Falls back to one hour."""
    m = RESET.search(text or '')
    if m:
        h, mi, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or '').lower()
        if ap == 'pm' and h < 12:
            h += 12
        if ap == 'am' and h == 12:
            h = 0
        lt = time.localtime(now)
        target = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, h % 24, mi, 0, 0, 0, -1))
        if target <= now:
            target += 86400
        return target + 60
    return now + 3600


class Claude:
    """The signed-in Claude Code CLI, with every tool switched off. One prompt in, one text out. A route marked
    `research` (the last rung of the ladder) may search the web and fetch pages. With `lookup` it may read and search the
    files of its working folder (the dossier of this one function), nothing else: no shell, no writing, no other folder."""

    def __init__(self, path='', timeout=900, research_timeout=2400, **_):
        self.path, self.timeout, self.research_timeout = path, timeout, research_timeout

    @staticmethod
    def tools(research, lookup=False):
        t = ','.join((['Read', 'Grep', 'Glob'] if lookup else []) + (['WebSearch', 'WebFetch'] if research else []))
        return ['--tools', t, '--allowedTools', t] if t else ['--tools', '']

    def ask(self, prompt, model, meta):
        exe = _find('claude', self.path)
        # --system-prompt replaces the agent's large default prompt: the call is one question, one answer, no tools.
        research = bool(meta.get('research'))
        lookup = bool(meta.get('lookup'))
        args = [exe, '-p', '--restricted', *self.tools(research, lookup), '--strict-mcp-config', '--disable-slash-commands', '--permission-mode', 'dontAsk',
                '--no-session-persistence', '--output-format', 'json', '--system-prompt', meta.get('system') or SYSTEM]
        if model:
            args += ['--model', model]
        r = run(args, timeout=self.research_timeout if research else self.timeout * 2 if lookup else self.timeout, stdin=prompt.encode(), env=_client_env(exe), cwd=meta['work'], tool='claude')
        if r.timed_out:
            raise Transient('claude did not answer in time')
        try:
            data = json.loads(r.out)
        except ValueError:
            data = None
        text = (data or {}).get('result') if isinstance(data, dict) else None
        blob = (r.out + r.err)[-2000:]
        if (isinstance(data, dict) and data.get('is_error')) or r.code:
            low = (str(text or '') + blob).lower()
            if 'limit' in low and ('reset' in low or 'usage' in low):
                raise Limited('provider:claude', _limit_until(str(text or '') + blob, time.time()), 'Claude usage limit reached')
            if 'login' in low or 'authenticat' in low or 'unauthorized' in low or 'credit' in low:
                raise Infra('provider:claude', 'Claude is not signed in or not allowed to run: ' + low[-200:])
            if 'overloaded' in low or '529' in low or '503' in low or 'timeout' in low or 'econn' in low or 'network' in low:
                raise Transient('claude: service busy')
            raise Transient('claude exited ' + str(r.code) + ': ' + blob[-200:])
        if not isinstance(text, str):
            raise Transient('claude returned no text')
        u = data.get('usage') or {}
        meta['tokens'] = [int(u.get('input_tokens', 0)) + int(u.get('cache_creation_input_tokens', 0)) + int(u.get('cache_read_input_tokens', 0)),
                          int(u.get('output_tokens', 0))]
        meta['served_by'] = ','.join(list((data.get('modelUsage') or {}).keys())[:3])
        if research:
            # searches as the client counts them (it does not count fetched pages), and the turns the answer took
            meta['web'] = [sum(int(m.get('webSearchRequests', 0)) for m in (data.get('modelUsage') or {}).values() if isinstance(m, dict)),
                           int(data.get('num_turns', 0))]
        return text


class Codex:
    """The signed-in Codex CLI in read-only mode with tools disabled."""

    def __init__(self, path='', timeout=900, **_):
        self.path, self.timeout = path, timeout

    def ask(self, prompt, model, meta):
        exe = _find('codex', self.path)
        out = Path(meta['work']) / 'codex-answer.txt'
        out.unlink(missing_ok=True)
        args = [exe, 'exec', '--ignore-user-config', '--skip-git-repo-check', '--ephemeral', '--sandbox', 'read-only',
                '-c', 'project_doc_max_bytes=0', '-c', 'web_search="disabled"', '-c', 'features.shell_tool=false',
                '--output-last-message', str(out)]
        if model:
            args += ['--model', model]
        r = run([*args, '-'], timeout=self.timeout, stdin=prompt.encode(), env=_client_env(exe), cwd=meta['work'], tool='codex')
        if r.timed_out:
            raise Transient('codex did not answer in time')
        if r.code or not out.exists():
            low = (r.out + r.err)[-3000:].lower()
            if 'usage limit' in low or 'rate limit' in low or 'quota' in low:
                raise Limited('provider:codex', _limit_until(low, time.time()), 'Codex usage limit reached')
            if 'login' in low or 'unauthorized' in low or 'not logged in' in low:
                raise Infra('provider:codex', 'Codex is not signed in')
            raise Transient('codex exited ' + str(r.code) + ': ' + low[-200:])
        return out.read_text(errors='replace')


# Codex was a second translator until 27 December 2026 (owner: not used any more). The class above stays as the record of how it was
# called; it is not a provider, so no route can name it.
PROVIDERS = dict(replay=Replay, ollama=Ollama, claude=Claude)
