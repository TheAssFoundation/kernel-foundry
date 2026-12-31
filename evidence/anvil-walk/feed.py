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
def contract_of(R, base, plans, buf=4096):
    """base: the contract Anvil made itself (its signature, stand-ins and globals). The objects come from the report."""
    c = copy.deepcopy(base); w = c['world']; c['variant'] = 'world+walked'; c['mood'] = 'wild'
    old = {n['name']: n for n in w['nodes']}; nodes, idx = [], {}
    def node(name, src, size, fields, **k):
        n = dict(kind='rec', fill=[[0, size]], ptrs=[], const=False, cname=(src or {}).get('cname', 'plain data'), tname=(src or {}).get('tname', 'u8'), id=len(nodes), name=name, size=size,
                 hot=[dict(kind='int', off=o, bits=8 * f['size'], signed=False, bool=False, path='at_%x' % o) for o, f in sorted(fields.items())], **k)
        idx[name] = n['id']; nodes.append(n); return n
    grow = {k[0]: k[1:] for k in reach_rule(plans)}
    for i, p in enumerate(c['params']):
        if p['role'] != 'node': continue
        src = w['nodes'][p['node']]; o = f'arg{i}'
        p['node'] = node(o, src, buf if o in grow else src['size'], {})['id']
    glob = {g['sym']: g for g in w['globals']}
    objs = [o for o in R['objects'] if not o.startswith('arg')]
    for o in sorted(objs, key=lambda o: o.count('.')):
        F = {k: f for k, f in R['objects'][o]['fields'].items()}
        end = max([k + f['size'] for k, f in F.items()] + [b for a, b in spans(R['objects'][o]['writes'])] + [1])
        sub = {q: int(q[len(o) + 1:], 16) for q in objs if q.startswith(o + '.') and '.' not in q[len(o) + 1:]}
        src = w['nodes'][glob[o]['node']] if o in glob else None
        size = src['size'] if src else (max(end, 576) + 127) // 64 * 64
        node(o, src, size, {k: f for k, f in F.items() if k not in sub.values() and k + f['size'] <= size}, **(dict(sym=o) if o in glob else {}))
    for o in objs:
        for q in objs:
            if q.startswith(o + '.') and '.' not in q[len(o) + 1:]:
                nodes[idx[o]]['ptrs'].append(dict(off=int(q[len(o) + 1:], 16), path='at_' + q[len(o) + 1:], to='node', ref=idx[q], choice=False))
    for s, g in glob.items():
        if s not in idx: n = w['nodes'][g['node']]; node(s, n, n['size'], {}, sym=s)
        g['node'] = idx[s]
    for s in w['stubs']:
        if 'refs' in s.get('ret', {}): s['ret']['refs'] = []
    for n in nodes:      # a pointer's own eight bytes are not filled
        for q in n['ptrs']: n['fill'] = [r for a, k in n['fill'] for r in ([a, q['off'] - a], [q['off'] + 8, a + k - q['off'] - 8]) if r[1] > 0]
    w['nodes'] = nodes
    return c, idx, grow
AREA = 0x100080000000
def addresses(c):
    at, out = 0, {}
    for n in c['world']['nodes']:
        if n.get('sym'): continue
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
        # a word with a value that decides has bits that decide: single bits too
        return self
    def value(self, bits, signed, bl=False):
        k, rng = self.here, self.rng; m = (1 << bits) - 1
        if k in self.top: return rng.choice([0, 1, self.top[k], rng.randrange(self.top[k] + 1), rng.randrange(self.top[k] + 1)]) & m
        r = rng.random()
        if k in self.pick and r < .5: return rng.choice(sorted(self.pick[k])) & m
        if r < .65: return 0
        if r < .8: return 1 << rng.randrange(bits)
        return super().value(bits, signed, bl)
WHERE = {}
def where_of(plans):
    for p in plans:
        for l in one(p)['raw']:
            if l.startswith('O '): _, o, x = l.split(' '); WHERE.setdefault(o, int(x, 16))
def setup():
    plans = json.load(open(W / 'plans.json')); R = build_report(EXE, plans); where_of(plans[:1] + plans)
    base = next(c for c in json.load(open(W / 'cands.json')) if c['variant'] == 'world')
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
        return real([c], *a, given=(tune, held))
    oracle._vote = vote
    w = Path(tempfile.mkdtemp(dir=W, prefix='walk1.')); t = time.time()
    try: o = pool.make_oracle(U, rec, w, KEY)
    except Unsupported as e: print('SET ASIDE:', e, getattr(e, 'struck', None)); print(w); sys.exit()
    print('ORACLE', o['contract']['variant'], o['stats'], round(time.time() - t), 's', w)
    json.dump(o, open(W / os.environ.get('SAVE', 'oracle.json'), 'w')); ex = collections.Counter(re.sub(r':?[0-9a-f]{16}', '', e) for e in o['tune_expected']); print(ex.most_common(12))
