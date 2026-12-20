"""Independent reduction of normalized per-vector B02 verdicts. No run or promotion credit."""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

PILOT = {('synthetic', 'tu_linkage'), ('organic', 'lines_in_buffer_lib')}
VERDICTS = ('pass', 'mismatch', 'compile_error', 'run_error', 'missing_output')


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def inventory(scope):
    require(scope in ('pilot', 'full'), 'Invalid scope')
    path = Path(__file__).with_name('B02-vectors.csv')
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    require(digest == '07983dc4a29afacd5d2c9efd6cf7b3c691161448e4d3da6464f38caf1d3a2f04',
            'B02 inventory differs from the reviewed version')
    expected = {}
    cases = set()
    excluded = 0
    for row in csv.DictReader(raw.decode().splitlines()):
        key = row['family'], row['case']
        if scope == 'pilot' and key not in PILOT:
            continue
        cases.add(key)
        if row['status'] == 'excluded_ub':
            excluded += 1
        else:
            require(row['status'] == 'eligible' and row['path'] not in expected, 'Invalid inventory')
            expected[row['path']] = key, row['git_blob_oid']
    return expected, cases, excluded


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), 'Duplicate JSON field')
    return dict(pairs)


def reduce_run(scope, lines):
    expected, cases, excluded = inventory(scope)
    seen = {}
    run = None
    for number, line in enumerate(lines, 1):
        row = json.loads(line, object_pairs_hook=unique)
        require(type(row) is dict and set(row) == {'run', 'path', 'git_blob_oid', 'verdict'}
                and all(type(v) is str and v.strip() for v in row.values()), f'Invalid row {number}')
        run = run or row['run']
        require(row['run'] == run, 'Mixed runs')
        path = row['path']
        require(path in expected, 'Unknown, out-of-scope or excluded vector '+path)
        require(path not in seen, 'Duplicate vector '+path)
        require(row['git_blob_oid'] == expected[path][1], 'Input revision differs for '+path)
        require(row['verdict'] in VERDICTS, 'Unknown verdict for '+path)
        seen[path] = row['verdict']
    missing = expected.keys() - seen.keys()
    if missing:
        raise ValueError(f'{len(missing)} missing records, first is {min(missing)}')
    by_case = defaultdict(Counter)
    for path, verdict in seen.items():
        by_case[expected[path][0]][verdict] += 1
    unscored = sorted('/'.join(key) for key in cases - by_case.keys())
    passed = sum(set(counts) == {'pass'} for counts in by_case.values())
    return dict(run=run, scope=scope, eligible_vectors=len(expected), excluded_ub=excluded,
                vectors=dict(Counter(seen.values())), eligible_cases=len(by_case),
                passed_cases=passed, unscored_cases=unscored,
                cases={'/'.join(k): dict(c) for k, c in by_case.items()},
                evidence='Aggregated supplied verdicts only. No kernel, boot or promotion credit.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scope', choices=('pilot', 'full'))
    parser.add_argument('results', type=Path)
    args = parser.parse_args()
    try:
        with args.results.open(encoding='utf-8') as f:
            report = reduce_run(args.scope, f)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(report, sort_keys=True, indent=2))
    return int(report['passed_cases'] != report['eligible_cases'])


if __name__ == '__main__':
    raise SystemExit(main())
