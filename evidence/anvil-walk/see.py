# SPDX-License-Identifier: GPL-2.0-only
from push import *
def show(plan, only=None):
    L, rc = go(EXE, plan); S = Lines(EXE)
    for l in L:
        t = l.split(); k = t[0]
        fr = S(int(t[1], 16), ret=k in 'CEV') if k in 'RwUGXZCEVBI' and len(t) > 1 else []
        s = ' < '.join('%s:%d' % (f[0], f[2]) for f in fr[:4])
        if only is None or re.search(only, s) or k in 'DGZT': print(l[:140], '   <-', s)
if __name__ == '__main__': show(eval(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None)
