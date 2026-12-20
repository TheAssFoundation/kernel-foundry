"""Order independence, denominator and admission checks. Synthetic verdicts only."""
import json
from score import inventory, reduce_run


def rejects(rows):
    try:
        reduce_run('pilot', rows)
    except ValueError:
        return
    raise AssertionError('Expected malformed or incomplete results to be refused')


for scope, totals in [('full', (1287, 99, 83, 3)), ('pilot', (180, 0, 2, 0))]:
    expected, _, _ = inventory(scope)
    rows = [json.dumps(dict(run='fixture', path=p, git_blob_oid=h, verdict='pass'))
            for p, (_, h) in expected.items()]
    report = reduce_run(scope, rows)
    assert (report['eligible_vectors'], report['excluded_ub'], report['passed_cases'],
            len(report['unscored_cases'])) == totals
    assert report['eligible_cases'] == totals[2]
    assert report == reduce_run(scope, reversed(rows))
    for status in ('compile_error', 'run_error', 'missing_output', 'mismatch'):
        change = rows[1:] + [rows[0].replace('"pass"', json.dumps(status))]
        bad = reduce_run(scope, change)
        assert bad['passed_cases'] == totals[2]-1 and bad['vectors']=={'pass':totals[0]-1,status:1}
        assert bad == reduce_run(scope, reversed(change))

rejects([])
rejects(rows[:-1])
rejects(rows+[rows[0]])
rejects([rows[0].replace('{','{"run":"fixture",')]+rows[1:])
for field, value in [('path','other'),('git_blob_oid','stale'),('run','repaired'),('verdict','skip')]:
    rejects([json.dumps(json.loads(rows[0])|{field:value})]+rows[1:])
print('PASS B02 reduction, pilot 180 and full 1287 eligible inputs, order, exclusions and error paths. Synthetic verdicts only.')
