#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Checks for REPRODUCE.md. Every command prints what it measured and ends with PASS or FAIL (exit status 0 or 1).

  kit.py doctor                     tools, versions, memory, RAM scratch
  kit.py corpus                     the built kernel and the function list against expected.json
  kit.py archive FILE DIR           check the archive's SHA-256 and unpack it into DIR (must not exist)
  kit.py config replay DIR | claude MODEL CALLS    write out/anvil/config.json
  kit.py queue FILE                 queue exactly the functions named in FILE
  kit.py judge FILE replay|live     how the functions named in FILE ended
"""
import hashlib, json, os, re, shutil, sqlite3, subprocess, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'out/anvil'
WANT = json.loads((ROOT / 'kit/expected.json').read_text())
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True
bad = 0


def line(ok, text):
    global bad
    bad += ok is False
    print(('ok    ' if ok else 'FAIL  ' if ok is False else 'note  ') + text)


def out(*cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        return r.returncode, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, str(e)


def names(path):
    return [x for x in Path(path).read_text().split('\n') if x]


def doctor():
    for tool in 'clang ld.lld llvm-nm llvm-objcopy rustc make bc flex bison perl cpio gcc curl xz zstd tar systemd-run findmnt'.split():
        line(shutil.which(tool) is not None, tool)
    for tool, args, want in (('clang', ['--version'], WANT['clang']), ('rustc', ['--version'], WANT['rustc']), ('python3', ['--version'], WANT['python'])):
        got = re.search(r'\d+\.\d+\.\d+', out(tool, *args)[1])
        got = got.group() if got else 'none'
        line(True if got == want else None, f'{tool} {got} (measured here with {want}; another version is allowed, but report it)')
        if tool == 'clang':      # world.py declares with __typeof_unqual__, which clang knows from 19 on
            major = int(got.split('.')[0]) if got != 'none' else 0
            line(major >= 19, f'clang {major} is 19 or later (functions with a world do not build with an older one)')
    try:
        import clang.cindex as c
        c.Index.create()
        line(True, "Python can load clang's parser (clang.cindex)")
    except Exception as e:
        line(False, f"Python cannot load clang's parser (clang.cindex): {e}")
    try:
        import compression.zstd  # noqa: F401
        line(True, 'Python has compression.zstd (3.14 or later)')
    except ImportError:
        line(False, 'Python 3.14 or later is needed (compression.zstd)')
    line(os.uname().machine == 'x86_64', 'x86-64')
    line(out('systemctl', '--user', 'show-environment')[0] == 0, 'systemd user session answers')
    Path('/tmp/opencode').mkdir(exist_ok=True)
    line(out('findmnt', '-T', '/tmp/opencode', '-n', '-o', 'FSTYPE')[1] == 'tmpfs', '/tmp/opencode is in RAM (tmpfs)')
    mem = {k: int(v.split()[0]) / 2**20 for k, v in (x.split(':') for x in Path('/proc/meminfo').read_text().splitlines())}
    line(mem['MemAvailable'] >= 12, f"{mem['MemAvailable']:.0f} GiB RAM available, at least 12 wanted")
    line(shutil.disk_usage(ROOT).free >= 5 * 2**30, f'{shutil.disk_usage(ROOT).free / 2**30:.0f} GiB free on disk, at least 5 wanted')
    for tool in 'claude bindgen qemu-system-x86_64'.split():
        line(True if shutil.which(tool) else None, f"{tool}{'' if shutil.which(tool) else ' is missing: ' + ('only step 7 needs it' if tool == 'claude' else 'only step 8 needs it')}")
    line(True if os.access('/dev/kvm', os.R_OK | os.W_OK) else None, '/dev/kvm usable (only step 8 needs it)')


def corpus():
    from anvil import census
    d = OUT / 'corpus/lab'
    m = json.loads((d / 'meta.json').read_text())
    line(m['kernel'] == WANT['kernel'], f"Linux {m['kernel']}")
    line(m['units'] == WANT['units'], f"{m['units']} C units, expected {WANT['units']}")
    same = m['vmlinux_sha256'] == WANT['vmlinux_sha256']
    line(True if same else None if m['compiler'] != 'clang version ' + WANT['clang'] else False,
         'the linked kernel is byte for byte the same as here' if same else f"the linked kernel differs ({m['compiler']}): results are for YOUR kernel")
    f = census.load(d)
    keys = sorted(x['key'] for x in f)
    digest = hashlib.sha256('\n'.join(keys).encode()).hexdigest()
    line(True if digest == WANT['functions_sha256'] else None if not same else False, f"{len(keys)} function records, expected {WANT['functions']}, " + ('same list' if digest == WANT['functions_sha256'] else 'ANOTHER list'))
    line((d / 'src').exists() or any(d.glob('src*')), 'source text packed (srcpack)')


def archive(file, dest):
    h = hashlib.sha256(Path(file).read_bytes()).hexdigest()
    line(h == WANT['archive_sha256'], f'SHA-256 {h}')
    if bad:
        return
    Path(dest).mkdir(parents=True)
    subprocess.run(['tar', '--zstd', '-xf', str(Path(file).resolve()), '-C', dest, '--strip-components=1', '--no-same-owner'], check=True)
    n = sum(1 for _ in Path(dest).rglob('*.rs'))
    line(n == WANT['archive_functions'], f"{n} translations, expected {WANT['archive_functions']}")


def config(kind, *a):
    if kind == 'replay':
        folder = Path(a[0]).resolve()
        c = dict(corpus='lab', workers=8, routes=[dict(provider='replay', model='', attempts=1)], providers=dict(replay=dict(folder=str(folder), concurrency=4)))
        line(folder.is_dir(), f'replay from {folder}')
    else:
        c = dict(corpus='lab', workers=8, routes=[dict(provider='claude', model=a[0], attempts=3)], providers=dict(claude=dict(concurrency=3, max_calls=int(a[1]))))
        line(re.fullmatch(r'claude-[a-z]+-[\d-]+', a[0]) is not None, f'model {a[0]} (a full model ID, not an alias), at most {int(a[1])} calls per run')
    if not bad:
        (OUT / 'config.json').write_text(json.dumps(c, indent=1) + '\n')


def queue(file):
    ks = names(file)
    r = subprocess.run([str(ROOT / 'anvil/bin/anvil'), 'add', '--headers', '--match', '^(' + '|'.join(map(re.escape, ks)) + ')$'], capture_output=True, text=True)
    print(r.stdout.strip() or r.stderr.strip())
    d = json.loads(r.stdout)
    line(d['added'] + d['already_known'] == len(ks), f"{d['added']} added, {d['already_known']} already there, {len(ks)} asked for")


def judge(file, kind):
    ks = names(file)
    db = sqlite3.connect(f"file:{OUT}/{os.environ.get('ANVIL_STATE', 'state')}/anvil.sqlite?mode=ro", uri=True)
    cols = [r[1] for r in db.execute('pragma table_info(items)')]
    rows = {r[0]: r[1:] for r in db.execute(f"select key,state,{'reason' if 'reason' in cols else 'null'},data from items")}
    miss = [k for k in ks if k not in rows]
    n = Counter(rows[k][0] for k in ks if k in rows)
    first = sum(1 for k in ks if k in rows and rows[k][0] == 'verified' and (json.loads(rows[k][2]).get('result') or {}).get('attempts_total') == 1)
    print(f'{len(ks)} functions:', ', '.join(f'{v} {k}' for k, v in n.most_common()), f'· {first} verified at the first attempt')
    for k in ks:
        if k in rows and rows[k][0] != 'verified':
            print(f'  {rows[k][0]:12} {k}  {(rows[k][1] or "")[:200]}')
    ended = sum(n[s] for s in ('verified', 'weak', 'exhausted', 'unsupported', 'parked'))
    line(not miss and ended == len(ks), f'{ended} of {len(ks)} ended')
    share = n['verified'] / len(ks)
    line(share >= WANT[kind + '_at_least'], f"{share:.1%} verified; here it was {WANT[kind + '_here']}; at least {WANT[kind + '_at_least']:.0%} wanted")


if __name__ == '__main__':
    cmd = dict(doctor=doctor, corpus=corpus, archive=archive, config=config, queue=queue, judge=judge).get(sys.argv[1] if len(sys.argv) > 1 else '')
    if not cmd:
        sys.exit(__doc__)
    try:
        cmd(*sys.argv[2:])
    except TypeError as e:
        sys.exit(f'{e}\n{__doc__}')
    print('FAIL' if bad else 'PASS')
    sys.exit(bool(bad))
