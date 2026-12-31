# SPDX-License-Identifier: GPL-2.0-only
"""Deterministic input vectors for a contract. Boundary values, values taken
from the function's own constants, structured strings and plain noise.

Two disjoint sets come out: `tune`, whose failures the translator may see,
and `held`, which it never sees. A translation is only accepted on both."""
import hashlib, random, re, struct
from .contract import MAXCAP, MAXSTR

WORDS = [b'', b'0', b'1', b'-1', b'+1', b'123', b'0x10', b'0X1f', b'010', b'0b101', b'18446744073709551615', b'18446744073709551616',
         b'-9223372036854775808', b'9223372036854775807', b'2147483647', b'2147483648', b'-2147483648', b'4294967295', b'4294967296',
         b'y', b'n', b'Y', b'N', b'on', b'off', b'true', b'false', b'  12', b'12\n', b'12 ', b'1e3', b'abc', b'ABC', b'aBc', b'a', b'\n', b' ',
         b'%d', b'/dev/sda1', b'key=value', b'a,b,c', b'a.b', b'1.5', b'1k', b'1M', b'1G', b'ff', b'FF', b'deadbeef',
         b'01234567-89ab-cdef-0123-456789abcdef', b'00:11:22:33:44:55', b'192.168.0.1', b'hello world', b'Hello, World!', b'\t\x7f\x80\xff',
         b'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaab', b'0123456789abcdefghijklmnopqrstuvwxyz']
LENGTHS = [0, 1, 2, 3, 4, 5, 7, 8, 9, 15, 16, 17, 31, 32, 33, 63, 64, 65, 127, 128, 129, 200, 255, 256]


def boundaries(bits, signed):
    v = {0, 1, 2, 3, 7, 8, 9, 10, 11, 15, 16, 17, 31, 32, 33, 63, 64, 65, 99, 100, 101, 127, 128, 129, 255, 256, 257, 999, 1000, 1001}
    for k in range(1, bits + 1):
        v |= {(1 << k) - 1, 1 << k, (1 << k) + 1}
    for k in range(1, 20):
        v |= {10 ** k - 1, 10 ** k, 10 ** k + 1}
    if signed:
        v |= {-x for x in list(v)}
        v |= {-(1 << (bits - 1)), (1 << (bits - 1)) - 1, -(1 << (bits - 1)) + 1}
    mask = (1 << bits) - 1
    return sorted({x & mask for x in v})


def literals(text):
    """Integer and string constants written in the function itself."""
    ints = set()
    for m in re.finditer(r'(?<![\w.])(0[xX][0-9a-fA-F]+|\d+)[uUlL]*(?![\w.])', text):
        try:
            x = int(m.group(1), 0) if not (m.group(1).startswith('0') and m.group(1).isdigit() and len(m.group(1)) > 1) else int(m.group(1), 8)
        except ValueError:
            continue
        ints |= {x - 1, x, x + 1}
    strs = [m.group(1).encode('latin1', 'replace').decode('unicode_escape', 'replace').encode('latin1', 'replace')
            for m in re.finditer(r'"((?:[^"\\\n]|\\.){1,64})"', text)]
    chars = [m.group(1).encode().decode('unicode_escape', 'replace').encode('latin1', 'replace') for m in re.finditer(r"'((?:[^'\\]|\\.){1,4})'", text)]
    return sorted(x for x in ints if x >= 0), strs + chars


class Gen:
    def __init__(self, c, fn_text, seed):
        self.c, self.rng = c, random.Random(seed)
        self.lits, strs = literals(fn_text)
        self.words = WORDS + strs
        self.alphabet = b''.join(strs) or b'abc'

    def integer(self, p, small=None):
        rng, bits = self.rng, p['bits']
        mask = (1 << bits) - 1
        if p['governs']:
            return rng.choice(LENGTHS) if rng.random() < .8 else rng.randint(0, MAXCAP)
        if p.get('bool'):
            return rng.getrandbits(1)
        if p.get('small') and rng.random() < .95:
            return rng.choice([0, 1, 2, 3, 7, 8, 15, 16, 31, 32, 33, 62, 63]) if rng.random() < .4 else rng.randrange(64)
        r = rng.random()
        if r < .40:
            return rng.choice(boundaries(bits, p['signed']))
        if r < .55 and self.lits:
            return rng.choice(self.lits) & mask
        if r < .75:
            return rng.randint(0, 40) if not p['signed'] or rng.random() < .7 else (-rng.randint(1, 40)) & mask
        return rng.getrandbits(rng.randint(1, bits)) & mask

    def text(self, n):
        rng = self.rng
        r = rng.random()
        if r < .35:
            w = rng.choice(self.words)
            if rng.random() < .3 and w:
                w = bytearray(w); w[rng.randrange(len(w))] = rng.choice(self.alphabet + b'\x00Az09 '); w = bytes(w)
            if rng.random() < .25:
                w = w + rng.choice(self.words)
            if rng.random() < .15:
                w = rng.choice([b' ', b'\t', b'\n', b'-', b'+', b'0']) + w
            return w
        if r < .55:
            return bytes(rng.choice(self.alphabet + b'abcXYZ019 _-') for _ in range(n))
        if r < .65:
            return bytes([rng.choice(b'a\x00\xff ')]) * n
        if r < .75:
            return bytes(rng.randrange(32, 127) for _ in range(n))
        return rng.randbytes(n)

    def vector(self):
        rng, c = self.rng, self.c
        ints = {i: self.integer(p) for i, p in enumerate(c['params']) if p['role'] == 'int'}
        out = b''.join(struct.pack('<Q', ints[i]) for i in sorted(ints))
        prev = None
        for i, p in enumerate(c['params']):
            if p['role'] == 'rec':
                out += bytes([rng.randrange(256)]) + b'\0\0' + self.record(p)
                for s in p['ptrs']:
                    if s['mode'] == 'kid':
                        k = s['kid']
                        if k['kind'] == 'str':
                            body = self.text(rng.choice(LENGTHS))[:k['size'] - 1].replace(b'\x00', b'\x01')
                            out += struct.pack('<H', len(body)) + (body + bytes(k['size']))[:k['size']]
                        else:
                            r = rng.random()
                            body = bytes(k['size']) if r < .4 else rng.randbytes(k['size']) if r < .7 else (self.text(k['size']) + bytes(k['size']))[:k['size']]
                            out += b'\0\0' + body
                for _ in p.get('lists', []):
                    out += bytes([rng.choice([0, 1, 1, 2, 3])])      # entries on this list
                continue
            if p['role'] != 'buf':
                continue
            alias = rng.randrange(256)
            if p['len'] == 'cstr':
                body = self.text(rng.choice(LENGTHS))[:MAXSTR].replace(b'\x00', b'\x01') if rng.random() < .97 else b''
                if prev is not None and rng.random() < .45:   # related strings reach the interesting comparisons
                    body = self.relate(prev)[:MAXSTR].replace(b'\x00', b'\x01')
                out += bytes([alias]) + struct.pack('<H', len(body)) + body
            else:
                cap = ints[p['len']['by']] * p['elem'] if 'by' in p['len'] else p['len']['fixed'] * p['elem']
                body = (self.text(cap) + bytes(cap))[:cap] if rng.random() < .8 else rng.randbytes(cap)
                if prev is not None and rng.random() < .45:
                    body = (self.relate(prev) + bytes(cap))[:cap]
                out += bytes([alias]) + b'\0\0' + body
            prev = body
        return out

    def record(self, p):
        """Bytes of one record: every scalar field gets a value chosen like an integer argument."""
        rng = self.rng
        r = rng.random()
        body = bytearray(p['size']) if r < .5 else bytearray(rng.randbytes(p['size']))
        if r < .08:
            return bytes(body)      # all zero / all noise also happen
        for l in p['leaves']:
            if l['kind'] == 'int':
                n = l['bits'] // 8
                v = self.integer(dict(bits=l['bits'], signed=l['signed'], governs=False, bool=l.get('bool')))
                body[l['off']:l['off'] + n] = (v & ((1 << l['bits']) - 1)).to_bytes(n, 'little')
            elif l['kind'] == 'bits':
                a, b = l['bit'] // 8, (l['bit'] + l['width'] + 7) // 8
                cur = int.from_bytes(body[a:b], 'little')
                sh, mask = l['bit'] - a * 8, (1 << l['width']) - 1
                v = rng.choice([0, 1, mask, rng.getrandbits(l['width'])]) & mask
                body[a:b] = ((cur & ~(mask << sh)) | (v << sh)).to_bytes(b - a, 'little')
            elif l.get('elem') and rng.random() < .6:
                e = l['elem']
                for k in range(0, l['size'] - e + 1, e):
                    v = self.integer(dict(bits=e * 8, signed=False, governs=False))
                    body[l['off'] + k:l['off'] + k + e] = (v & ((1 << (e * 8)) - 1)).to_bytes(e, 'little')
        return bytes(body)

    def relate(self, a):
        rng = self.rng
        r = rng.random()
        if r < .35 or not a:
            return a
        b = bytearray(a)
        if r < .65:
            b[rng.randrange(len(b))] ^= rng.choice([1, 0x20, 0x80, 0xff])
            return bytes(b)
        if r < .8:
            return bytes(b[:rng.randrange(len(b) + 1)])
        if r < .9:
            return bytes(b) + self.text(rng.choice([1, 2, 8]))
        i = rng.randrange(len(b)); j = rng.randrange(i, len(b) + 1)
        return bytes(b[i:j])   # a substring, for search functions


def exhaustive(c):
    """All boundary combinations when the function only takes a few small integers."""
    ps = c['params']
    if any(p['role'] != 'int' for p in ps) or not ps:
        return None
    if sum(1 if p.get('bool') else p['bits'] for p in ps) <= 12:      # the entire input space fits: test all of it
        sets = [[0, 1] if p.get('bool') else list(range(1 << p['bits'])) for p in ps]
    else:
        sets = [[0, 1] if p.get('bool') else list(range(64)) if p.get('small') else boundaries(p['bits'], p['signed']) for p in ps]
    total = 1
    for s in sets:
        total *= len(s)
    if total > 6000:
        return None
    out = [b'']
    for s in sets:
        out = [o + struct.pack('<Q', x) for o in out for x in s]
    return out


def make(c, fn_text, key, tune=3000, held=1500):
    seed = int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], 'little')
    if c.get('world'):
        return _make_world(c, fn_text, seed, tune, held)
    big = sum(p['size'] + sum(s['kid']['size'] for s in p['ptrs'] if s['mode'] == 'kid') for p in c['params'] if p['role'] == 'rec')
    if big > 1000:      # large records: fewer inputs, the same megabytes
        tune, held = max(400, tune * 1000 // big), (max(200, held * 1000 // big) if held else 0)
    sets = []
    for label, n in (('tune', tune), ('held', held)):
        g = Gen(c, fn_text, f'{seed}:{label}')
        seen, vs = set(), []
        if label == 'tune':
            for v in exhaustive(c) or []:
                seen.add(v); vs.append(v)
        tries = 0
        while len(vs) < n + (len(exhaustive(c) or []) if label == 'tune' else 0) and tries < n * 20:
            tries += 1
            v = g.vector()
            if v not in seen:
                seen.add(v); vs.append(v)
        sets.append(vs)
    tune_set = set(sets[0])
    sets[1] = [v for v in sets[1] if v not in tune_set]
    return sets[0], sets[1]


class WorldGen(Gen):
    """Inputs for a contract with a world, in the order worlddrv.py reads them: integers, buffers, objects, the tape."""

    def integer(self, p, small=None):
        """Arguments: with a calm mood mostly small ones, because many are indices into a table."""
        if self.c.get('mood', 'wild') != 'wild' and p.get('role') and not p.get('governs') and not p.get('bool') and self.rng.random() < (.98 if self.c['mood'] == 'small' else .8):
            if self.c['mood'] == 'small':        # an index into an array of one (per processor, per clock), a shift, a count
                return self.rng.choice([0, 0, 0, 0, 0, 1, 1, 2, 3])
            return self.rng.choice([0, 0, 1, 1, 2, 3, 4, 5, 7, 8, 16]) if self.rng.random() < .8 else self.rng.randrange(64)
        return super().integer(p)

    def value(self, bits, signed, bl=False):
        rng, mood = self.rng, self.c['mood']
        if bl:
            return rng.getrandbits(1)
        if mood == 'small' and rng.random() < .98:
            return rng.choice([0, 0, 0, 0, 1, 1, 2, 3]) & ((1 << bits) - 1)
        if mood != 'wild' and rng.random() < .85:
            return rng.choice([0, 0, 0, 1, 1, 2, 3, 4, 8]) & ((1 << bits) - 1)
        return self.integer(dict(bits=bits, signed=signed, governs=False)) & ((1 << bits) - 1)

    LOCK = re.compile(r'(?:lock|mutex|sem|rwsem)\.(?:\w+\.)*(?:owner|count|val|counter|value)\b|(?:^|\.)owner\.counter$')

    def absent(self, n, p, share):
        """1 when this pointer of an object is NULL in this input, 0 when it points at its object."""
        return int(self.rng.random() < share)

    def answer(self):
        """What a call returns: mostly success, sometimes an error number, sometimes anything."""
        rng = self.rng
        r = rng.random()
        if r < .35:
            return 0
        if r < .55:
            return rng.choice([1, 1, 2, 3, 8, 16])
        if r < .72:
            return -rng.choice([1, 2, 4, 5, 11, 12, 14, 16, 17, 22, 28, 95, 110, 512, 517, *([l for l in self.lits if 0 < l < 4096] or [22])]) & (2 ** 64 - 1)
        if r < .85:
            return self.integer(dict(bits=32, signed=False, governs=False))
        return rng.getrandbits(64)

    def vector(self):
        rng, c = self.rng, self.c
        plain = dict(c, params=[p for p in c['params'] if p['role'] == 'int' or p['role'] == 'buf'])
        if any(isinstance(p.get('len'), dict) and 'by' in p['len'] for p in plain['params']):
            back = {id(p): i for i, p in enumerate(plain['params'])}
            plain['params'] = [dict(p, len=dict(by=back[id(c['params'][p['len']['by']])])) if isinstance(p.get('len'), dict) and 'by' in p['len'] else p for p in plain['params']]
        self.c = plain
        try:
            out = [super().vector()]
        finally:
            self.c = c
        for n in c['world']['nodes']:
            f = 0 if rng.random() < .6 else rng.randrange(256)
            out.append(bytes([f if f != 0x5a else 0xa5]))      # 0x5a5a5a5a is an address of the test program
            for h in n['hot']:
                if h['kind'] == 'int':
                    self.here = n['name'], h['path']
                    v = self.value(h['bits'], h['signed'], h.get('bool'))
                    if h['path'].endswith('sequence'):
                        v &= ~1          # a sequence count is odd only while somebody writes: a reader would wait for ever
                    elif self.LOCK.search(h['path']) and rng.random() < .8:
                        v = 0            # nobody holds the lock
                    out.append(v.to_bytes(h['bits'] // 8, 'little'))
                elif h['kind'] == 'bits':
                    m = (1 << h['width']) - 1
                    out.append((rng.choice([0, 1, m, rng.getrandbits(h['width'])]) & m).to_bytes(8 if h['width'] > 32 else 4, 'little'))
                elif n['kind'] == 'str':
                    out.append((self.text(rng.choice([0, 1, 3, 8, 20, 63])) + bytes(64))[:h['size']])
                elif h.get('elem', 1) > 1 and rng.random() < .8:
                    e = h['elem']
                    out.append((b''.join(self.value(e * 8, False).to_bytes(e, 'little') for _ in range(h['size'] // e)) + bytes(h['size']))[:h['size']])
                else:
                    r = rng.random()
                    out.append(bytes(h['size']) if r < .4 else (self.text(h['size']) + bytes(h['size']))[:h['size']] if r < .7 else rng.randbytes(h['size']))
            null = {'linked': 0, 'small': .02}.get(c['mood'], .08)
            out.append(bytes(self.absent(n, p, .5 if p.get('chain') else null) for p in n['ptrs'] if p['choice']))
        out.append(bytes(rng.choice([0, 0, 1, 2]) for n in c['world']['nodes'] for _ in n.get('lists', [])))
        from .world import TAPE
        calm = c['mood'] != 'wild'
        for _ in range(TAPE):
            v = 0 if calm and rng.random() < .3 else self.answer()
            r = rng.random() * (4 if c['mood'] == 'linked' else 1)
            if r < .2:       # the top byte decides for a call that returns a pointer: none, an error pointer, otherwise an object
                v = v & (2 ** 56 - 1) | (0x7E if r < .1 else 0x7D) << 56
            out.append(v.to_bytes(8, 'little'))
        return b''.join(out)


IM = b'ANVILIM1'      # ends the bytes of a recorded input (real.py; worlddrv.py, `im`); an end piece GN may follow it


def with_image(v, image):
    """The input v, whose objects the driver then overwrites with a recording."""
    return v + image + len(image).to_bytes(4, 'little') + IM


def real(c, fn_text, key, images, tune=32, held=16):
    """Inputs from recordings: each one with different answers of the functions it calls (those come from the input)."""
    g, sets = WorldGen(c, fn_text, key + ':real'), ([], [])
    for im in images:
        for k in range(tune + held):
            sets[k >= tune].append(with_image(g.vector(), im))
    first = set(sets[0])
    return list(dict.fromkeys(sets[0])), [v for v in dict.fromkeys(sets[1]) if v not in first]


GN = b'ANVILGN1'      # ends an input that says more than the contract's bytes (worlddrv.py, `gv`); no stored input ends so


class VariedGen(WorldGen):
    """Inputs for the tier `vary` (A-GEN1, 0.6.5): counters stand where one step reaches zero. The preempt counter is 0 or 1 in
    three of four inputs (a disable and enable pair, or a lone enable, then calls the scheduler), any other named integer is 0, 1, 2 or all ones half the time."""
    COUNT = (0, 0, 0, 1, 1, 1, 2, 3)      # with the top bit ("no reschedule needed") in three of ten

    def value(self, bits, signed, bl=False):
        rng = self.rng
        if bl:
            return rng.getrandbits(1)
        if getattr(self, 'here', ('', ''))[0] == '__preempt_count':
            return rng.choice(self.COUNT) | (rng.random() < .3) << (bits - 1)
        if rng.random() < .5:
            m = (1 << bits) - 1
            return rng.choice((0, 0, 1, 1, 1, 2, 2, 3, m, m - 1, m >> 1, (m >> 1) + 1)) & m
        return super().value(bits, signed, bl)


def end(c, v, nodes=None, null=None, count=0):
    """The input v with an end piece for the driver (worlddrv.py, `gv`): one byte for every object (0 as before, odd:
    every byte the contract does not name is its own value, even: one such byte in eight), one for every parameter
    (1: NULL is passed instead of the object or buffer), one for the preempt counter (0 as the input says; 1..4 see there)."""
    nn, ps = len(c['world']['nodes']), c['params']
    if v.endswith(GN):
        v = v[:-(nn + len(ps) + 9)]
    e = bytearray(nn + len(ps) + 1)
    for k, b in (nodes or {}).items():
        e[k] = b
    if null is not None:
        e[nn + null] = 1
    e[-1] = count
    return v + bytes(e) + GN


def varied(c, fn_text, key, deep=(), n=600, most=400):
    """Inputs for the tier `vary`. First inputs of `deep` (answer of the C -> inputs it accepted, or a plain list) with the preempt
    counter at 0 and at 1, if the function has it; then n of VariedGen, three in four with varied bytes in objects or a
    NULL for an argument itself. Whether the C copes with a NULL is for the C to say."""
    if not c.get('world'):
        return []
    weight = sum(x['size'] for x in c['world']['nodes'])
    if weight > 60_000:
        n, most = max(150, n * 60_000 // weight), max(100, most * 60_000 // weight)
    g, rng, seen = VariedGen(c, fn_text, key + ':vary'), random.Random(key + ':vary:end'), {}
    nn, ps = len(c['world']['nodes']), c['params']
    if any(x['name'] == '__preempt_count' for x in c['world']['nodes']):
        rows, pick = [list(dict.fromkeys(x)) for x in (deep.values() if isinstance(deep, dict) else [deep])], []
        while rows and len(pick) < most:      # one of every answer in turn: the rare answers are the far corners of the function
            rows = [x for x in rows if x]
            pick += [x.pop(rng.randrange(len(x))) for x in rows][:most - len(pick)]
        for v in pick:
            for count in (1, 2):
                seen.setdefault(end(c, v, count=count))
    ptrs = [i for i, p in enumerate(ps) if p['role'] in ('node', 'buf')]
    have = len(seen)
    for i in range(n * 2):
        if len(seen) - have >= n:
            break
        v, kind = g.vector(), i % 4
        if kind:
            nodes = {k: rng.randrange(1, 256) for k in range(nn) if kind == 3 or rng.random() < .5} if kind != 2 or not ptrs else {}
            v = end(c, v, nodes, rng.choice(ptrs) if ptrs and (kind == 2 or kind == 3 and rng.random() < .15) else None)
        seen.setdefault(v)
    return list(seen)


def _make_world(c, fn_text, seed, tune, held):
    weight = sum(n['size'] + n.get('lead', 0) + n.get('room', 0) for n in c['world']['nodes'])
    tune, held = min(tune, 1500), min(held, 700)
    if weight > 60_000:       # every object is filled and compared for every input
        tune, held = max(400, tune * 60_000 // weight), (max(200, held * 60_000 // weight) if held else 0)
    sets = []
    for label, n in (('tune', tune), ('held', held)):
        g, seen = WorldGen(c, fn_text, f'{seed}:{label}'), {}
        for _ in range(n * 3):
            if len(seen) >= n:
                break
            seen.setdefault(g.vector())
        sets.append(list(seen))
    first = set(sets[0])
    return sets[0], [v for v in sets[1] if v not in first]


def shapes(c, vs, key, n=3000):
    """The given inputs again with other pointer shapes: a NULL here, a record that points to itself there, a second object
    behind the first (driver.py, `mix`). Whether the C copes with a shape is for the C to say."""
    slots = sum(len(p['ptrs']) for p in c['params'] if p['role'] == 'rec')
    if not slots or not vs:
        return []
    rng, out = random.Random(key + ':shapes'), []
    for i in range(n):
        m = bytearray(slots)
        for k in ([i % slots] if i % 3 else [i % slots, *(rng.randrange(slots) for _ in range(rng.randint(1, 4)))]):      # mostly one change at a time
            m[k] = rng.choice((1, 1, 2, 3, 3))
        out.append(vs[rng.randrange(len(vs))] + bytes(m) + b'MIX!')
    return out


def pack(vs):
    return struct.pack('<I', len(vs)) + b''.join(struct.pack('<I', len(v)) + v for v in vs)
