"""Summary of unsteady.py's output. python3 evidence/anvil-unt/sum.py FILE.json   Written with AI assistance (Claude)."""
import json, sys, collections, re
R = json.load(open(sys.argv[1])); c = collections.Counter(); k = collections.Counter(); f = collections.Counter(); e = collections.Counter()
for r in R:
    if r.get('error'):
        c['no test under today\'s Anvil'] += 1; e[re.sub(r'\d+', 'N', r['error'])[:90]] += 1; continue
    steady = not r.get('moved_counted')
    v = ('passes, strong' if r.get('strong') else 'passes, the C wavers (unsteady)' if r.get('unsteady') else 'passes, weak') if r.get('verdict') == 'pass' else 'REFUSED (' + str(r.get('stage')) + ')' if r.get('verdict') else 'no stored Rust'
    c[v] += 1
    if r.get('moved'):
        for name, n in (r.get('kinds') or {}).items():
            k[name] += 1
        for a, b in (r.get('first') or [])[:1]:
            f[re.sub(r'0x[0-9a-f]+|\b[0-9a-f]{8,}\b|\d+', 'N', a)[:100]] += 1
print(len(R), 'functions')
for name, C in (('the stored Rust on a test made today', c), ('why no test', e), ('functions whose C still answers differently on 4 runs, by what differs', k), ('first differing line', f)):
    print('\n' + name)
    for x, n in C.most_common(14):
        print(f'  {n:5}  {x}')
