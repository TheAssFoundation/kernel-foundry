"""Offline counting regression for the published runner, independent of container launches.
With a path argument read an exact local copy of run_phases.py. No network or writes.
"""
import collections, hashlib, itertools, json, sys
from pathlib import Path
from types import SimpleNamespace as NS

BLOB = "d9196babeb242954cd327c928eb71ea09da96ec3"
SHA256 = "bf8f72a9ba96c969107d5dcdc6852dba35d72c76534e82d157736cbbe5107d1d"
path = Path(sys.argv[1])
source = path.read_bytes()
if hashlib.sha256(source).hexdigest() != SHA256 or hashlib.sha1(b"blob %d\0" % len(source)+source).hexdigest() != BLOB:
    raise SystemExit("Different runner revision. No evaluation.")
lines = source.decode("utf8").splitlines(keepends=True)
# Only the original aggregation statements. The executor, imports and handlers never run.
piece = lines[455:515]
if piece[0].strip() != "all_vectors_skipped = True" or "case_results.items()" not in piece[1]:
    raise SystemExit("Review line offsets.")
def aggregate(corrected):
    part = piece[:]
    if corrected:
        part[0:2] = [part[1], "    " + part[0]]
    ns = {"__builtins__": {}}
    exec("def count(case_results, VectorExitCode, totals, args, junit_suites, JUnitCase, failures, still_active):\n"
         + "".join(part), ns)
    return ns['count']
def run(count, cases):
    totals = collections.Counter()
    totals["failed_cases"] = set()
    codes = NS(SKIP="s", PASS="p", FAIL="f", BENCHMARK="b", NO_COMPARE="n")
    results = {k:NS(test_case=k, vector_results=[(i, NS(exit_code=x)) for i,x in enumerate(v)]) for k,v in cases}
    count(results, codes, totals, NS(no_compare=False), collections.defaultdict(list), NS, [], {})
    return (totals["tested_cases"], totals["skipped_cases"], totals["passed_vectors"],
            totals["skipped_vectors"], totals["failed_vectors"], len(totals["failed_cases"]))
groups = [('one_pass','p'),('container_of','s'),('doubleneg_lib','ssss'),('modeselect_lib','sssss')]
observations = {}
for change in [False,True]:
    count = aggregate(change)
    freq = collections.Counter(run(count, order) for order in itertools.permutations(groups))
    expected = {(i,4-i,1,10,0,0):6 for i in range(1,5)} if not change else {(1,3,1,10,0,0):24}
    if dict(freq) != expected:
        raise SystemExit("Unexpected counters " + str(freq))
    observations["local_control" if change else "published"] = [
        dict(tested_cases=t[0], skipped_cases=t[1], passed_vectors=t[2], skipped_vectors=t[3],
             failed_vectors=t[4], failed_cases=t[5], permutations=v) for t,v in sorted(freq.items())]
    if change:
        # Also check mixed pass, fail and skip, including a partial case. No case with zero vectors.
        for order in itertools.permutations(groups + [('mixed','sfp')]):
            if run(count, order)!=(2,3,2,11,1,1):
                raise SystemExit("Mixed-result regression failed")
        observations['mixed_control_orders_checked']=120
print(json.dumps(dict(runner_git_blob=BLOB, runner_sha256=SHA256, lines="456-515",
    fixture=groups, scope="Synthetic exit codes, original aggregation block only. No translation score.",
    change="Reset all_vectors_skipped at the start of every case, in memory only.",
    **observations),indent=2))
