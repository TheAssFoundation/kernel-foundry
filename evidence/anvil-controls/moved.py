"""What the re-judging of every stored result with Anvil 0.6.3 moved: the state of each function before the first
event of the run (event 214857, 29 Dec 2026 06:14) against its state now. Reads the store read-only. Functions that
were stored two to four times (a header reached by several spellings of its path) count once: they were merged at the
start of the run, so the totals before are smaller than the 28,375 + 4,124 records counted then.
python3 evidence/anvil-controls/moved.py > evidence/anvil-controls/moved-0.6.3.txt"""
import collections, json, sqlite3
c = sqlite3.connect('file:out/anvil/state/anvil.sqlite?mode=ro', uri=True)
FIRST = 214857
STATES = {'verified', 'weak', 'unsupported', 'exhausted', 'parked', 'host', 'new', 'check'}
before = {}
for key, kind in c.execute("select key, kind from events where n < ? order by n", (FIRST,)):
    k = kind.split(' ')[0]
    if k == 'taken': k = 'host'          # taken out of the queue as a program of the build machine
    if k in STATES or kind.startswith('unsupported') or kind.startswith('set aside'): before[key] = 'unsupported' if (kind.startswith('unsupported') or kind.startswith('set aside')) else k
now = {key: (state, reason) for key, state, reason in c.execute("select key, state, reason from items")}
merged = {key for key, in c.execute("select key from events where kind = 'doubles merged'")}
moves = collections.Counter(); samples = collections.defaultdict(list); why = collections.Counter()
for key, (state, reason) in now.items():
    b = before.get(key, 'set aside')     # a function set aside as unsupported has no event of its own
    moves[(b, state)] += 1
    if b != state:
        if len(samples[(b, state)]) < 6: samples[(b, state)].append(f"{key}: {reason[:110]}")
        import re
        why[(b, state, re.sub(r'\d+', 'N', reason)[:90])] += 1
gone = [k for k in before if k not in now]
print(f"functions now {len(now)}, with a state before the run {len(before)}, records gone since (doubles merged into one) {len(gone)}")
print("\nbefore -> now: functions")
for (b, s), n in sorted(moves.items(), key=lambda x: -x[1]): print(f"  {b:>18} -> {s:<12} {n}")
print("\nwhy, for those that moved (numbers replaced by N)")
for (b, s, r), n in sorted(why.items(), key=lambda x: -x[1])[:25]: print(f"  {n:5} {b} -> {s}: {r}")
print("\nexamples")
for (b, s), rows in samples.items():
    print(f"  {b} -> {s}")
    for r in rows: print("     ", r)
