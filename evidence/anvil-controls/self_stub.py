"""Which stored results were judged against a C that is only a recorded call to itself (extern inline, no body emitted)? A-OR1."""
import sys, json, collections
sys.path.insert(0, '.')
from anvil.commands import _store
store = _store(); hit = collections.defaultdict(list); n = 0
for state in ('verified', 'weak', 'exhausted', 'parked'):
    for it in store.select(state=state):
        o = it['data'].get('oracle')
        if not o: continue
        try: o = store.get_json(o)
        except Exception: continue
        n += 1
        name = it['key'].split('::')[-1]
        if any(s.get('name') == name for s in ((o.get('contract') or {}).get('world') or {}).get('stubs', [])): hit[state].append(it['key'])
print(json.dumps(dict(looked=n, hit=hit), indent=1))
