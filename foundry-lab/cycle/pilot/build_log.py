# SPDX-License-Identifier: GPL-2.0-only
"""Classify builder output. Keep every byte of the noisy Rust preparation step."""
import gzip
import re
import sys
from pathlib import Path

DIAGNOSTIC = re.compile(
    r'(?i)(\bwarning\b|\bwarn(?:\[|:)|\berror\b|orphan section|fatal:|objtool:|not found|no such file)')
STOP = re.compile(r'^(?:HOLD(?:\s|:)|[\w.]+(?:Error|Exception):)')
COUNT = re.compile(r'^warning: \d+ warnings? emitted\s*$')
BINDGEN = re.compile(rb'^\[[0-9TZ:.+\-]+ +WARN +bindgen::')


def diagnose(code, text):
    """Prefer a named stop over make's trailing status and rustc's warning count."""
    last = stop = detail = summary = ''
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        last = line
        if STOP.match(line):
            stop = line
        elif DIAGNOSTIC.search(line):
            if COUNT.match(line):
                summary = line
            else:
                detail = line
    if not code and not (detail or stop or summary):
        return None
    lead = f'Builder exit {code}' if code else 'Build refused despite exit 0'
    primary = stop or (last if code else detail or summary) or 'No output'
    extra = detail or summary
    msg = lead + ' · ' + primary[:225]
    if extra and extra != primary and extra not in primary:
        msg += ' · ' + extra[:120]
    return msg[:310]


def capture(dest, stream, console):
    # Some bindgen versions can print the very same log record 90,000 times.
    # Only fold byte-identical repeats. Keep the original stream in the receipts.
    total = repeats = 0
    seen = set()
    diagnostic = ''
    with gzip.open(dest, 'xb', compresslevel=3) as saved:
        for raw in stream:
            total += len(raw)
            if total > 128 * 1024**2 or dest.stat().st_size > 16 * 1024**2:
                raise ValueError('Rust preparation log exceeds budget')
            saved.write(raw)
            if BINDGEN.match(raw) and len(raw) <= 4096:
                if raw in seen:
                    repeats += 1
                    continue
                if len(seen) < 1024:
                    seen.add(raw)
            console.write(raw)
            if not diagnostic:
                diagnostic = diagnose(0, raw.decode(errors='replace')) or ''
    if repeats:
        console.write(f'Folded {repeats} duplicate bindgen records. Full stream in {dest.name}\n'.encode())
    if diagnostic:
        raise ValueError(diagnostic)


if __name__ == '__main__':
    try:
        capture(Path(sys.argv[1]), sys.stdin.buffer, sys.stdout.buffer)
    except (OSError, ValueError) as exc:
        sys.stdout.buffer.flush()
        raise SystemExit('HOLD · Rust preparation · ' + str(exc))
