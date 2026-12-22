# SPDX-License-Identifier: GPL-2.0-only
"""Capture a finished Kbuild tree as a corpus: one preprocessed file and one
exact command per C translation unit. Runs inside the RAM build scope."""
import sys, os, re, json, shlex, hashlib, subprocess, shutil
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from compression import zstd

work, stage, jobs = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
src, build = work / 'linux-7.3.8', work / 'build'
(stage / 'i').mkdir(parents=True, exist_ok=True)
PREFIX = str(work).encode()


def first_command(text):
    """savedcmd_x.o := CC ... -c -o x.o x.c [; objtool ...]"""
    m = re.match(r'savedcmd_(\S+) := (.*)', text)
    if not m:
        return None
    lex = shlex.shlex(m.group(2), posix=True, punctuation_chars=';&|')
    lex.whitespace_split = True
    argv = []
    for tok in lex:
        if tok and set(tok) <= set(';&|'):
            break
        argv.append(tok)
    return m.group(1), argv


def one(cmdfile):
    try:
        head = cmdfile.read_text(errors='replace').split('\n', 1)[0]
        got = first_command(head)
        if not got:
            return None
        obj, argv = got
        if not argv or not obj.endswith('.o') or not argv[-1].endswith('.c') or '-c' not in argv:
            return None
        if not re.search(r'(^|/)clang(-\d+)?$', argv[0]):
            return dict(obj=obj, skipped='not clang: ' + argv[0])
        keep, skip = [], False
        for a in argv[1:-1]:
            if skip:
                skip = False
                continue
            if a == '-o':
                skip = True
                continue
            if a == '-c' or a.startswith('-Wp,-MMD') or a.startswith('-Wp,-MD'):
                continue
            keep.append(a)
        source = argv[-1]
        p = subprocess.run([argv[0], *keep, '-E', '-o', '-', source], cwd=build, capture_output=True, timeout=300)
        if p.returncode:
            return dict(obj=obj, skipped='preprocess failed: ' + p.stderr.decode(errors='replace')[-300:])
        text = p.stdout.replace(PREFIX, b'/k')
        h = hashlib.sha256(text).hexdigest()
        (stage / 'i' / (h + '.i.zst')).write_bytes(zstd.compress(text, level=9))
        rel = os.path.relpath((build / source).resolve(), src) if not source.startswith('/') else os.path.relpath(source, src)
        if rel.startswith('..'):
            rel = 'build/' + os.path.relpath((build / source).resolve(), build)
        return dict(obj=obj, source=rel, i=h, bytes=len(text), cc=argv[0],
                    flags=[a.replace(str(work), '/k') for a in keep])
    except Exception as e:  # one unit never loses the corpus
        return dict(obj=str(cmdfile), skipped=type(e).__name__ + ': ' + str(e)[:200])


cmds = sorted(build.rglob('.*.o.cmd'))
with ThreadPoolExecutor(jobs) as pool:
    rows = [r for r in pool.map(one, cmds) if r]
good = [r for r in rows if 'i' in r]
with (stage / 'tu.jsonl').open('w') as f:
    for r in sorted(good, key=lambda r: r['obj']):
        f.write(json.dumps(r, sort_keys=True) + '\n')
with (stage / 'skipped.jsonl').open('w') as f:
    for r in rows:
        if 'i' not in r:
            f.write(json.dumps(r, sort_keys=True) + '\n')
shutil.copy(build / '.config', stage / 'config')
shutil.copy(build / 'System.map', stage / 'System.map')
nm = subprocess.run(['llvm-nm', '--defined-only', '-S', '--size-sort', str(build / 'vmlinux')], capture_output=True, text=True)
(stage / 'vmlinux.nm').write_text(nm.stdout)
ver = subprocess.run(['clang', '--version'], capture_output=True, text=True).stdout.splitlines()[0]
meta = dict(kernel='7.3.8', arch='x86_64', compiler=ver, units=len(good), skipped=len(rows) - len(good),
            bytes=sum(r['bytes'] for r in good), config_sha256=hashlib.sha256((build / '.config').read_bytes()).hexdigest(),
            vmlinux_sha256=hashlib.sha256((build / 'vmlinux').read_bytes()).hexdigest())
(stage / 'meta.json').write_text(json.dumps(meta, indent=1, sort_keys=True) + '\n')
print(json.dumps(meta))
