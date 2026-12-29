# SPDX-License-Identifier: GPL-2.0-only
"""Which processors Anvil may work on.

Owner, 29 December 2026, on a 16-core processor: "save me 2 rest is for work". Two whole cores, with every thread of
them, stay the owner's; a run is kept on the others by the kernel (the launcher gives its scope this list as
AllowedCPUs) and starts one worker per processor it has. The owner's cores are the two with the lowest numbers: the
numbering is the same at every boot.

One setting changes it: `owner_cores` in out/anvil/config.json (0: no core is kept free), or for one command
ANVIL_OWNER_CORES=N, or ANVIL_CPUS=LIST for an exact list (empty: no limit).

    python3 -B -m anvil.cpus      prints the list for the launcher, e.g. 2-15,18-31 (nothing: no limit)
"""
import json, os, sys
from pathlib import Path

OWNER_CORES = 2
SMALLEST_SHARED = 8      # with fewer cores than this nothing is set aside: low priority has to do
SYS = Path('/sys/devices/system/cpu')


def parse(text):
    """'0-3,8' as a list of numbers. ValueError for anything else."""
    out = []
    for part in text.strip().split(','):
        a, _, b = part.partition('-')
        a, b = int(a), int(b or a)
        if a > b or b > 8192:
            raise ValueError(text)
        out.extend(range(a, b + 1))
    return out


def spell(numbers):
    """Numbers the way the kernel writes them: '2-15,18-31'."""
    parts, numbers = [], sorted(set(numbers))
    i = 0
    while i < len(numbers):
        j = i
        while j + 1 < len(numbers) and numbers[j + 1] == numbers[j] + 1:
            j += 1
        parts.append(str(numbers[i]) if i == j else f'{numbers[i]}-{numbers[j]}')
        i = j + 1
    return ','.join(parts)


def work(siblings, owner=OWNER_CORES):
    """`siblings`: for every processor the threads of its core. The processors that are not the owner's, or None when
    nothing is set aside (owner 0, a small computer, or cores that cannot be told apart)."""
    cores = sorted({tuple(sorted(c)) for c in siblings})
    if owner <= 0 or len(cores) < SMALLEST_SHARED or owner >= len(cores):
        return None
    mine = {n for c in cores[:owner] for n in c}
    rest = sorted({n for c in cores[owner:] for n in c})
    return None if mine & set(rest) else rest


def topology(sys_cpu=SYS):
    return [parse((sys_cpu / f'cpu{n}/topology/thread_siblings_list').read_text()) for n in parse((sys_cpu / 'online').read_text())]


def setting(out=None, env=os.environ):
    """How many cores stay the owner's: ANVIL_OWNER_CORES, then owner_cores in the config, then 2."""
    if env.get('ANVIL_OWNER_CORES', '').strip().isdecimal():
        return int(env['ANVIL_OWNER_CORES'])
    try:
        v = json.loads((Path(out or env.get('ANVIL_OUT', '')) / 'config.json').read_text()).get('owner_cores')
        if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
            return v
    except (OSError, ValueError, AttributeError):
        pass
    return OWNER_CORES


def allowed(out=None, env=os.environ, sys_cpu=SYS):
    """The list for the scope ('' = no limit). A fault in reading the machine never stops a run: then there is no limit."""
    if 'ANVIL_CPUS' in env:
        try:
            return spell(parse(env['ANVIL_CPUS'])) if env['ANVIL_CPUS'].strip() else ''
        except ValueError:
            return ''
    try:
        w = work(topology(sys_cpu), setting(out, env))
    except (OSError, ValueError):
        return ''
    return spell(w) if w else ''


def workers():
    """One worker per processor this process may run on: inside the launcher's scope those are the work processors."""
    try:
        return max(1, len(os.sched_getaffinity(0)))
    except (AttributeError, OSError):
        return max(1, os.cpu_count() or 1)


if __name__ == '__main__':
    print(allowed(sys.argv[1] if len(sys.argv) > 1 else None))
