"""A-SM5: the planted defects in the booted kernel, with the states from Smatch's values counted apart.
    python3 evidence/anvil-smatch/count_vm.py evidence/anvil-smatch/smatch-in-kernel-40.json
Written with AI assistance (Claude)."""
import json, sys, collections
rows = json.load(open(sys.argv[1]))
out = collections.Counter(); plants = {}; rust = {}; states = collections.Counter(); who = []
for r in rows:
    out[r.get('outcome', '?').split(':')[0]] += 1
    calls = r.get('calls') or ([r] if 'rust' in r or 'varied' in r else [])
    for c in calls:
        for tag, v in c.items():
            if isinstance(v, dict) and (tag == 'rust' or tag.startswith('plant')) and v.get('outcome') == 'ran':
                d = (plants if tag != 'rust' else rust).setdefault((r['name'], tag), dict(real=False, varied=False, smatch=False))
                d['real'] |= bool(v.get('told'))
        for s in c.get('varied', []):
            kind = 'smatch' if s['what'].startswith('smatch') else 'varied'
            states[kind, s['c']] += 1
            for tag, v in s.items():
                if isinstance(v, dict) and (tag == 'rust' or tag.startswith('plant')):
                    d = (plants if tag != 'rust' else rust).setdefault((r['name'], tag), dict(real=False, varied=False, smatch=False))
                    if v.get('told'):
                        if kind == 'smatch' and not (d['real'] or d['varied']):
                            who.append((r['name'], tag, s['what']))
                        d[kind] = True
print('functions:', dict(out))
print('states:', {f'{k} ({c})': n for (k, c), n in sorted(states.items())})
n = len(plants)
print(f"planted defects that ran: {n}")
print(f"  told on a real call                      {sum(d['real'] for d in plants.values())}")
print(f"  told on a real call or a nudged state    {sum(d['real'] or d['varied'] for d in plants.values())}")
print(f"  ... or on a state from Smatch's values   {sum(d['real'] or d['varied'] or d['smatch'] for d in plants.values())}")
print(f"  told on a Smatch state at all            {sum(d['smatch'] for d in plants.values())}")
print(f"right translations: {len(rust)}; told apart on a real call {sum(d['real'] for d in rust.values())}, on a nudged state {sum(d['varied'] for d in rust.values())}, on a Smatch state {sum(d['smatch'] for d in rust.values())}")
for w in who:
    print('  told only by a Smatch state:', *w)
