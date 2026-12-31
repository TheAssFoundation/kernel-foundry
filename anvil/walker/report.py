# SPDX-License-Identifier: GPL-2.0-only
"""The report: everything the runs saw, put together per object and per line. Nothing here comes from the C text."""
from push import *
def widths(exe):
    out = {}
    for l in run(['llvm-objdump', '-d', '--no-show-raw-insn', exe], timeout=60).out.splitlines():
        m = re.match(r'\s*([0-9a-f]+):\s+(\S+)\s*(.*)', l)
        if m: out[int(m[1], 16)] = (m[2], m[3])
    return out
def width(ins):
    op, args = ins
    if op.startswith(('xsave', 'fxsave', 'xrstor')): return 0
    m = re.match(r'(?:mov|cmp|test|add|sub|inc|dec|or|and|xor|bt|btr|bts|xchg|rep|stos)\w*?([bwlq])$', op)
    if op.startswith('rep') or 'stos' in args: return 1
    return {'b': 1, 'w': 2, 'l': 4, 'q': 8}.get(m[1] if m else '', 8)
def build_report(exe, plans):
    S, wd = Lines(exe), widths(exe)
    at = lambda ip, ret=False: next((f'{f[0]}:{f[2]}' for f in S(ip, ret)[::1] if f[2] and f[0] not in ('get_current', 'constant_test_bit', 'arch_atomic_read', '__clear_user', '__preempt_count_add')), '?')
    objs, decide, calls, ends, faults, edges, user = {}, {}, {}, {}, {}, collections.defaultdict(set), set()
    for plan in plans:
        r = one(plan); where = {}; follow = {}
        for l in r['raw']:
            if l.startswith('O '): _, o, x = l.split(' '); where.setdefault(o, int(x, 16)); objs.setdefault(o, dict(at=[], fields={}, writes=set(), align=1))
        for o, off, v, ip, k in r['reads']:
            f = objs.setdefault(o, dict(at=[], fields={}, writes=set(), align=1))['fields'].setdefault(off, dict(size=0, read=set(), write=set()))
            f['size'] = max(f['size'], width(wd.get(ip, ('', '')))); f['write' if k == 'w' else 'read'].add(at(ip))
        for l in r['raw']:
            t = l.split(' ')
            if t[0] == 'W': objs.setdefault(t[1], dict(at=[], fields={}, writes=set(), align=1))['writes'].add((int(t[2], 16), int(t[3])))
            if t[0] in 'GX' and len(t) > 1: faults.setdefault((t[0], at(int(t[1], 16)), wd[int(t[1], 16)][0]), plan)
            if t[0] == 'K': calls.setdefault(t[1], set()).add(' '.join(t[4:])[:60])
        for a, b, size, ip in r['cmps']: decide.setdefault(at(ip, True), set()).add((a, b, size))
        user.update(o for n, o, off, ip in r['user'])      # touched by an instruction that has an exception-table entry
        e = r['end'] or ''; ends.setdefault(('returns %x' % (int(e.split()[1], 16) & 255)) if e.startswith('D') else {'Z': 'stops: bad address at ', 'G': 'stops: not an address at ', 'T': 'never ends'}.get(e[:1], e[:1]) + (at(int(e.split()[1], 16)) if len(e.split()) > 1 and e[0] in 'ZG' else ''), plan)
    return dict(objects=objs, decide=decide, calls=calls, ends=ends, faults=faults, user=user)
def spans(xs):
    out = []
    for a, n in sorted(xs):
        if out and a <= out[-1][1]: out[-1][1] = max(out[-1][1], a + n)
        else: out.append([a, a + n])
    return out
if __name__ == '__main__':
    R = build_report(EXE, json.load(open(W / 'plans.json')))
    for o, x in R['objects'].items():
        print('OBJECT', o)
        small = {k: f for k, f in x['fields'].items() if f['read'] or len(x['fields']) < 40}
        for off, f in sorted(small.items())[:14]: print('   +0x%x  %d bytes' % (off, f['size']), 'read by', sorted(f['read']) if f['read'] else '-', '| written by', sorted(f['write']) if f['write'] else '-')
        print('   bytes changed:', [('0x%x' % a, '0x%x' % b) for a, b in spans(x['writes'])][:12])
    print('DECIDES'); [print('  ', k, sorted(('%x' % a, '%x' % b, s) for a, b, s in v)[:6]) for k, v in R['decide'].items()]
    print('CALLS'); [print('  ', k, sorted(v)[:3]) for k, v in R['calls'].items()]
    print('FAULTS'); [print('  ', *k) for k in R['faults']]
    print('ENDS'); [print('  ', k, v) for k, v in R['ends'].items()]
