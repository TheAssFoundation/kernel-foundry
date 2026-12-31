# SPDX-License-Identifier: GPL-2.0-only
"""The report turned into a setup for Anvil as it is (0.7.1, 0.7.2): nothing in Anvil is changed, only `given` inputs and a contract."""
from report import *
import copy
def reach_rule(plans):
    """Places written at an offset that was read from a field: `object + field`. (object, width) -> field."""
    out = {}
    for plan in plans:
        r = one(plan); seen = {}
        for l in r['raw']:
            t = l.split(' ')
            if t[0] in 'Rw' and len(t) >= 5:
                o, off, v = t[2], int(t[3], 16), int(t[4], 16)
                if off >= 0x100 and off in seen and seen[off][0] != o: out.setdefault((o, *seen[off]), set()).add(off)
                if t[0] == 'R':
                    for n in (4, 8):
                        x = v & (256**n - 1)
                        if 0x100 <= x < 2**20: seen.setdefault(x, (o, off, n))
            if t[0] == 'K':
                for o, off in re.findall(r'\[(\S+) ([0-9a-f]+)\]', l):
                    if int(off, 16) in seen and seen[int(off, 16)][0] != o: out.setdefault((o, *seen[int(off, 16)]), set()).add(int(off, 16))
    return out
def values(R, plans):
    """What each field was set to in the runs that got further, and what lines compared."""
    out = collections.defaultdict(set)
    for p in plans:
        for s in p:
            if s.startswith('set '):
                _, o, off, n, v = s.split(' '); out[o, int(off, 16), int(n)].add(int(v, 16))
    return out
FAR = 1 << 20
ARGS = os.environ.get('WALK_ARGS', '1') != '0'      # 0: as the first trial was, nothing kept of what lies behind an argument
def contract_of(R, base, plans, buf=4096):
    """base: the contract Anvil made itself (its signature, stand-ins and globals). The objects come from the report."""
    c = copy.deepcopy(base); w = c['world']; c['variant'] = 'world+walked'; c['mood'] = 'wild'
    old = {n['name']: n for n in w['nodes']}; nodes, idx = [], {}
    def node(name, src, size, fields, **k):
        n = dict(kind='rec', fill=[[0, size]], ptrs=[], const=False, cname=(src or {}).get('cname', 'plain data'), tname=(src or {}).get('tname', 'u8'), id=len(nodes), name=name, size=size,
                 hot=[dict(kind='int', off=o, bits=8 * f['size'], signed=False, bool=False, path='at_%x' % o) for o, f in sorted(fields.items()) if o + f['size'] <= size], **k)
        idx[name] = n['id']; nodes.append(n); return n
    grow = {k[0]: k[1:] for k in reach_rule(plans)}
    for i, p in enumerate(c['params']):
        if p['role'] != 'node': continue
        src = w['nodes'][p['node']]; o = f'arg{i}'
        # 0.7.4: an object an argument points at keeps what the walk saw in it (fields that decide, pointers that were followed), like any other
        F = (R['objects'].get(o) or {}).get('fields', {}) if ARGS else {}
        kids = {int(q[len(o) + 1:], 16) for q in R['objects'] if q.startswith(o + '.') and '.' not in q[len(o) + 1:]} if ARGS else set()
        F = {k: f for k, f in F.items() if k < FAR}; kids = {k for k in kids if k < FAR}      # a read before the object (a negative offset) or far behind it is not a field of it
        end = max([k + f['size'] for k, f in F.items()] + [k + 8 for k in kids] + [1])
        size = buf if o in grow else max(src['size'], (end + 63) // 64 * 64)
        p['node'] = node(o, src, size, {k: f for k, f in F.items() if k not in kids and not any(a < k + f['size'] and k < a + 8 for a in kids) and k + f['size'] <= size})['id']
    glob = {g['sym']: g for g in w['globals']}
    objs = [o for o in R['objects'] if o not in idx and (ARGS or not o.startswith('arg'))]
    for o in sorted(objs, key=lambda o: o.count('.')):
        F = {k: f for k, f in R['objects'][o]['fields'].items() if k < FAR}
        end = max([k + f['size'] for k, f in F.items()] + [b for a, b in spans(R['objects'][o]['writes']) if b < FAR] + [1])
        sub = {q: int(q[len(o) + 1:], 16) for q in objs if q.startswith(o + '.') and '.' not in q[len(o) + 1:]}
        src = w['nodes'][glob[o]['node']] if o in glob else None
        size = src['size'] if src else (max(end, 576) + 127) // 64 * 64
        node(o, src, size, {k: f for k, f in F.items() if k not in sub.values() and k + f['size'] <= size}, **(dict(sym=o) if o in glob else {}))
    for o in [o for o in R['objects'] if o in idx]:
        for q in objs:
            if q.startswith(o + '.') and '.' not in q[len(o) + 1:] and int(q[len(o) + 1:], 16) + 8 <= nodes[idx[o]]['size']:
                nodes[idx[o]]['ptrs'].append(dict(off=int(q[len(o) + 1:], 16), path='at_' + q[len(o) + 1:], to='node', ref=idx[q], choice=False))
    for s, g in glob.items():
        if s not in idx: n = w['nodes'][g['node']]; node(s, n, n['size'], {}, sym=s)
        g['node'] = idx[s]
    for s in w['stubs']:
        if 'refs' in s.get('ret', {}): s['ret']['refs'] = []
    for n in nodes:      # a pointer's own eight bytes are not filled
        for q in n['ptrs']: n['fill'] = [r for a, k in n['fill'] for r in ([a, q['off'] - a], [q['off'] + 8, a + k - q['off'] - 8]) if r[1] > 0]
    w['nodes'] = nodes
    # 0.7.4, the three gaps of the driver (worlddrv.py). WALK_GAPS leaves some out, for the controls: a user memory, b registers, c addresses.
    gaps, wk, at = os.environ.get('WALK_GAPS', 'abc'), {}, PLACE
    if 'b' in gaps: wk['regs'] = True
    if 'a' in gaps and [o for o in R.get('user', ()) if o in idx and not nodes[idx[o]].get('sym')]: wk['user'] = sorted(idx[o] for o in R['user'] if o in idx and not nodes[idx[o]].get('sym'))
    if 'c' in gaps:
        wk['placed'] = {}
        for g in sorted(w['globals'], key=lambda g: g['sym']):
            size = (nodes[g['node']]['size'] + 4095) // 4096 * 4096
            if g['define'] and at + size < PLACE_END: wk['placed'][g['sym']] = at; at += size + 65536
    c['walked'] = wk
    return c, idx, grow
PLACE, PLACE_END, UBASE = 0x30000000, 0x58000000, 0x200000000000
AREA = 0x100080000000
def addresses(c):
    at, out = 0, {}
    wk = c.get('walked') or {}
    for n in c['world']['nodes']:
        if n.get('sym'):
            if n['sym'] in (wk.get('placed') or {}): out[n['name']] = wk['placed'][n['sym']]
            continue
        if n['id'] in (wk.get('user') or ()): out[n['name']] = UBASE + (n['id'] << 26); continue      # worlddrv.py, ualloc
        out[n['name']] = AREA + at + 4096; at += (n['size'] + 8192 + 15) // 16 * 16
    return out
class Walked(vectors.WorldGen):
    """Anvil's own generator, except that a field takes what the report says decides something, half the time."""
    def setup(self, R, plans, c, grow):
        v = values(R, plans); addr = addresses(c); self.pick, self.top = {}, {}
        n = {x['name']: x for x in c['world']['nodes']}
        for (o, off, size), xs in v.items():
            ys = set()
            for x in xs:
                hit = [q for q, a in WHERE.items() if a <= x < a + 2**20]      # an address in the walk: the same object's address in the test
                ys.add(addr[hit[0]] + x - WHERE[hit[0]] if hit and hit[0] in addr else x)
            self.pick.setdefault((o, 'at_%x' % off), set()).update(ys)
        for o, (fo, foff, fn) in grow.items(): self.top[fo, 'at_%x' % foff] = n[o]['size'] - 8
        # 0.7.4: a run of the walk on which the C returned is an input as it stands: what it set, and nothing (0) elsewhere.
        def there(x):
            hit = [q for q, a in WHERE.items() if a <= x < a + 2**20]
            return addr[hit[0]] + x - WHERE[hit[0]] if hit and hit[0] in addr else x
        self.runs, self.replay, self.arg = [], None, {id(p): i for i, p in enumerate(c['params'])}
        try: back = json.load(open(W / 'walk.json')).get('returned', [])
        except (OSError, ValueError): back = []
        for i in back if os.environ.get('WALK_REPLAY', '1') != '0' else []:
            run = {}
            for s in plans[i] if i < len(plans) else []:
                t = s.split(' ')
                if t[0] == 'set': run[t[1], 'at_%x' % int(t[2], 16)] = there(int(t[4], 16))
                elif t[0] == 'arg' and t[2] == '=': run['arg', int(t[1])] = there(int(t[3], 16))
            if run not in self.runs: self.runs.append(run)
        # a word with a value that decides has bits that decide: single bits too
        return self
    def integer(self, p, small=None):
        if self.replay is not None and ('arg', self.arg.get(id(p))) in self.replay: return self.replay['arg', self.arg[id(p)]] & (2**p.get('bits', 64) - 1)
        return super().integer(p, small) if small is not None else super().integer(p)
    def value(self, bits, signed, bl=False):
        k, rng = self.here, self.rng; m = (1 << bits) - 1
        if self.replay is not None and k != self.other: return self.replay.get(k, 0) & m
        if k in self.top: return rng.choice([0, 1, self.top[k], rng.randrange(self.top[k] + 1), rng.randrange(self.top[k] + 1)]) & m
        r = rng.random()
        if k in self.pick and r < .5: return rng.choice(sorted(self.pick[k])) & m
        if r < .65: return 0
        if r < .8: return 1 << rng.randrange(bits)
        return super().value(bits, signed, bl)
    def vector(self):
        # four inputs of ten are a run of the walk on which the C returned; half of those with one field left to chance
        self.replay = self.rng.choice(self.runs) if self.runs and self.rng.random() < .4 else None
        self.other = self.rng.choice(sorted(self.pick) or [None]) if self.replay is not None and self.rng.random() < .5 else None
        v = super().vector()
        if not (self.c.get('walked') or {}).get('user'): return v
        r, n = self.rng.random(), self.rng.randrange(8)      # the last eight bytes: which user accesses fault (bit n: the n-th); none in half of the inputs,
        m = 0 if r < .5 else 1 << n if r < .75 else (2**64 - 1) >> n << n if r < .9 else self.rng.getrandbits(10)      # one, every one from the n-th on (a retry fails too), or a few
        return v + m.to_bytes(8, 'little')
WHERE = {}
def where_of(plans):
    for p in plans:
        for l in one(p)['raw']:
            if l.startswith('O '): _, o, x = l.split(' '); WHERE.setdefault(o, int(x, 16))
def setup():
    plans = json.load(open(W / 'plans.json')); R = build_report(EXE, plans); where_of(plans[:1] + plans)
    cs = json.load(open(W / 'cands.json')); base = next((c for c in cs if c['variant'] == 'world'), cs[0])
    c, idx, grow = contract_of(R, base, plans)
    g = {}
    for label in ('tune', 'held'): g[label] = Walked(c, text, KEY + ':walked:' + os.environ.get('SEED', '') + label).setup(R, plans, c, grow)
    tune = list(dict.fromkeys(g['tune'].vector() for _ in range(1500))); held = [v for v in dict.fromkeys(g['held'].vector() for _ in range(700)) if v not in set(tune)]
    if os.environ.get('PLAIN'):      # only the objects of the report; the values are Anvil's own
        for label, n in (('tune', 1500), ('held', 700)): q = vectors.WorldGen(c, text, KEY + ':plain:' + label); g[label + 'v'] = list(dict.fromkeys(q.vector() for _ in range(n)))
        tune, held = g['tunev'], [v for v in g['heldv'] if v not in set(g['tunev'])]
    return c, tune, held, grow, g['tune']
if __name__ == '__main__':
    c, tune, held, grow, g = setup()
    print('offsets that come from a field:', grow)
    for n in c['world']['nodes']: print(n['id'], n['name'], n['size'], [(h['path'], h['bits']) for h in n['hot']], [(q['path'], q['ref']) for q in n['ptrs']], n.get('sym', ''))
    print('values:', {k: ['%x' % x for x in sorted(v)] for k, v in g.pick.items()}, 'limits', g.top)
    real = oracle._vote
    def vote(cands, *a, **k):
        k['given'] = (tune, held); return real([c], *a[:8], **k)
    oracle._vote = vote
    w = Path(tempfile.mkdtemp(dir=W, prefix='walk1.')); t = time.time()
    try: o = pool.make_oracle(U, rec, w, KEY)
    except Unsupported as e: print('SET ASIDE:', e, getattr(e, 'struck', None)); print(w); sys.exit()
    print('ORACLE', o['contract']['variant'], o['stats'], round(time.time() - t), 's', w)
    json.dump(o, open(W / os.environ.get('SAVE', 'oracle.json'), 'w')); ex = collections.Counter(re.sub(r':?[0-9a-f]{16}', '', e) for e in o['tune_expected']); print(ex.most_common(12))
