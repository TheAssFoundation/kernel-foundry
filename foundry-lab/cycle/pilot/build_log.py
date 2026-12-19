# SPDX-License-Identifier: GPL-2.0-only
"""Classify builder output. Keep every byte of the noisy Rust preparation step."""
from collections import OrderedDict
import gzip
import re
import sys
from pathlib import Path

DIAGNOSTIC = re.compile(
    r'(?i)(\bwarning\b|\bwarn(?:\[|:)|\berror\b|orphan section|fatal:|objtool:|not found|no such file)')
STOP = re.compile(r'^(?:HOLD(?:\s|:)|[\w.]+(?:Error|Exception):)')
COUNT = re.compile(r'^warning: \d+ warnings? emitted\s*$')
# Keep the first actionable diagnostic across nested make and driver summaries.
CAUSE = re.compile(
    r'(?i)(?:\b(?:fatal |internal compiler )?error(?:\[[^\]]+\])?:'
    r'|\bundefined (?:reference|symbol)\b|\b(?:multiple definition|duplicate symbol)\b'
    r'|\brelocation (?:truncated|overflow|.*out of range)|\bno rule to make target\b'
    r'|\b(?:ld(?:\.lld|\.bfd|\.gold)?|lld): (?:cannot |failed to |unrecognized )'
    r'|\bfile format not recognized\b|\bobjtool:|\borphan section\b)')
TRAILER = re.compile(
    r'(?i)(?:\bcollect2: error: ld returned\b|error: (?:aborting due to|linker command failed)'
    r'|\b(?:g?make)(?:\[\d+\])?: \*\*\* .*?\bError \d+\b)')
# Only a recognized bindgen logger timestamp may differ between folded records.
BINDGEN = re.compile(rb'^\[\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)(?= +WARN +bindgen::)')


def diagnose(code, text):
    """Prefer a named stop over make's trailing status and rustc's warning count."""
    last = stop = cause = detail = summary = ''
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        last = line
        if STOP.match(line):
            stop = line
        elif COUNT.match(line) or TRAILER.search(line):
            summary = line
        elif not cause and CAUSE.search(line):
            cause = line
        elif DIAGNOSTIC.search(line):
            detail = line
    if not code and not (cause or detail or stop or summary):
        return None
    lead = f'Builder exit {code}' if code else 'Build refused despite exit 0'
    primary = stop or cause or (last if code else detail or summary) or 'No output'
    extra = cause or detail or (summary if not code else '')
    msg = lead + ' · ' + primary[:225]
    if extra and extra != primary and extra not in primary:
        msg += ' · ' + extra[:120]
    return msg[:310]


def capture(dest, stream, console):
    # Some bindgen versions can print the very same log record 90,000 times.
    # Preserve every byte in the receipt. The console keeps one example of
    # each recent message. Rotate the cache so a long run never stops folding.
    total = repeats = retained = 0
    seen = OrderedDict()
    diagnostic = ''
    with gzip.open(dest, 'xb', compresslevel=3) as saved:
        for raw in stream:
            total += len(raw)
            if total > 128 * 1024**2 or dest.stat().st_size > 16 * 1024**2:
                raise ValueError('Rust preparation log exceeds budget')
            saved.write(raw)
            stamp = BINDGEN.match(raw) if len(raw) <= 4096 else None
            if stamp:
                key = raw[stamp.end():]
                if key in seen:
                    seen.move_to_end(key)
                    repeats += 1
                    continue
                seen[key] = None
                retained += len(key)
                while len(seen) > 4096 or retained > 4 * 1024**2:
                    retained -= len(seen.popitem(last=False)[0])
            console.write(raw)
            if not diagnostic:
                diagnostic = diagnose(0, raw.decode(errors='replace')) or ''
    if repeats:
        console.write(f'Folded {repeats} repeated bindgen messages ignoring timestamps. Full stream in {dest.name}\n'.encode())
    if diagnostic:
        raise ValueError(diagnostic)


if __name__ == '__main__':
    try:
        capture(Path(sys.argv[1]), sys.stdin.buffer, sys.stdout.buffer)
    except (OSError, ValueError) as exc:
        sys.stdout.buffer.flush()
        raise SystemExit('HOLD · Rust preparation · ' + str(exc))
