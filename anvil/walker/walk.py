# SPDX-License-Identifier: GPL-2.0-only
"""Line by line: run one C function on nothing, let every line say what it needs, and push until every branch has gone both ways."""
import sys, os, re, json, subprocess, collections, tempfile, itertools, random
from pathlib import Path
from base import *
import clang.cindex as ci
oracle.VARIANT['walk'] = ['-O1', '-g', '-fsanitize-coverage=trace-pc-guard,trace-cmp', '-fno-inline-functions']
FN = rec['name']
START = [f'arg {i} ptr 0' if p['kind'] == 'ptr' else f'arg {i} = 0' for i, p in enumerate(rec['params'])]      # knows nothing: every pointer a fresh empty object, every number 0
def build():
    exe = W / 'walk'
    obj = U.obj(rec['tu'], 'walk', (FN,), W, ('\n', ()))
    und = sorted({l.split()[-1] for l in run(['llvm-nm', '-u', obj], timeout=60).out.splitlines()})
    und = [u for u in und if u.startswith('kc_')]
    src = census.load_i(C, U.rows[rec['tu']]['i'])
    tu = ci.Index.create().parse('u.i', args=['-x', 'cpp-output', *census.parse_flags(U.rows[rec['tu']]['flags']), '-Wno-everything'], unsaved_files=[('u.i', src.decode('utf8', 'surrogateescape'))])
    kind = {}
    for c in tu.cursor.get_children():
        if c.kind == ci.CursorKind.FUNCTION_DECL: kind['kc_' + c.spelling] = ('f', None)
        elif c.kind == ci.CursorKind.VAR_DECL: kind['kc_' + c.spelling] = ('v', c.type.spelling)
    fns_, vars_ = [], []
    for u in und: (vars_ if kind.get(u, ('f',))[0] == 'v' else fns_).append(u)
    at = {v: 0x10000000 + (i << 20) for i, v in enumerate(vars_)}
    T = '#include <stdint.h>\ntypedef uint64_t u64;u64 walk_stub(int,u64*);\n'
    T += 'const struct{const char*name;} STUBS[]={' + ''.join('{"%s"},' % f[3:] for f in fns_) + '{0}};const int NSTUBS=%d;\n' % len(fns_)
    T += 'const struct{const char*name;u64 at;} GLOBALS[]={' + ''.join('{"%s",%dull},' % (v[3:], a) for v, a in at.items()) + '{0,0}};const int NGLOBALS=%d;\n' % len(vars_)
    for i, f in enumerate(fns_): T += 'u64 %s(u64 a,u64 b,u64 c,u64 d,u64 e,u64 f){u64 v[6]={a,b,c,d,e,f};return walk_stub(%d,v);}\n' % (f, i)
    T += 'extern u64(*const kc_%s%s)(u64,u64,u64,u64,u64,u64);u64 ENTRY(u64 a,u64 b,u64 c,u64 d,u64 e,u64 f){return (*kc_%s%s)(a,b,c,d,e,f);}\n' % (oracle.ENTRY, FN, oracle.ENTRY, FN)
    (W / 'glue.c').write_text(T)
    r = run(['clang', '-fuse-ld=lld', '-no-pie', '-O1', '-g', '-w', '-o', exe, Path(__file__).parent / 'harness.c', W / 'glue.c', obj, *(f'-Wl,--defsym={v}={a}' for v, a in at.items())], timeout=200)
    if not r.ok: sys.exit('link: ' + r.err[-1500:])
    return exe, {v[3:]: kind[v][1] for v in vars_}, [f[3:] for f in fns_]
class Lines:
    def __init__(self, exe):
        self.exe, self.memo = exe, {}
        self.p = subprocess.Popen(['llvm-symbolizer', f'--obj={exe}', '--output-style=JSON'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    def __call__(self, a, ret=False):
        a = a - 1 if ret else a
        if a not in self.memo:
            self.p.stdin.write(hex(a) + '\n'); self.p.stdin.flush()
            fr = json.loads(self.p.stdout.readline()).get('Symbol', [])
            self.memo[a] = [(f['FunctionName'].replace('kc_', ''), re.sub(r'^/k/[^/]+/', '', f['FileName']).replace('./', ''), f['Line']) for f in fr]
        return self.memo[a]
def go(exe, plan, alarm=1, steps=None):
    """One run. `alarm`: the seconds after which it counts as never ending (harness.c); one by default."""
    a, b = W / f'plan.{os.getpid()}', W / f'log.{os.getpid()}'
    a.write_text('\n'.join(plan) + '\n'); b.unlink(missing_ok=True)
    r = subprocess.run(['timeout', '-s', 'KILL', str(alarm + 2), str(exe), str(a), str(b)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=dict(os.environ, WALK_ALARM=str(alarm), **({'WALK_STEPS': str(steps)} if steps else {})))
    L = b.read_text(errors='replace').splitlines() if b.exists() else []
    return L, r.returncode
if __name__ == '__main__':
    exe, V, F = build(); print('globals', len(V), 'called functions outside', len(F)); json.dump([V, F], open(W / 'names.json', 'w'))
    L, rc = go(exe, START); S = Lines(exe)
    print('exit', rc, 'lines', len(L))
    for l in L[:80]:
        t = l.split(); k = t[0]
        if k in 'RwUGXZCEVBI' and len(t) > 1:
            fr = S(int(t[1], 16), ret=k in 'CEV')
            print(l[:150], '   <-', ' < '.join('%s:%d' % (f[0], f[2]) for f in fr[:4]))
        else: print(l[:150])
