# SPDX-License-Identifier: GPL-2.0-only
"""Which places of the function a set of Anvil inputs runs, counted with the same probes the walker used."""
from push import *
import dead
COV = r'''
#include <stdint.h>
#include <sys/mman.h>
#include <fcntl.h>
#include <unistd.h>
#include <stdlib.h>
static uint64_t*m;
__attribute__((constructor)) static void up(void){int f=open(getenv("SEEN"),O_RDWR|O_CREAT,0644);(void)!ftruncate(f,1<<16);m=mmap(0,1<<16,3,MAP_SHARED,f,0);}
void __sanitizer_cov_trace_pc_guard_init(uint32_t*a,uint32_t*b){uint32_t n=0;for(;a<b;a++)*a=++n;}
void __sanitizer_cov_trace_pc_guard(uint32_t*g){if(*g&&m&&*g<8192)m[*g]=(uint64_t)__builtin_return_address(0);}
void __sanitizer_cov_trace_cmp1(uint8_t a,uint8_t b){} void __sanitizer_cov_trace_cmp2(uint16_t a,uint16_t b){} void __sanitizer_cov_trace_cmp4(uint32_t a,uint32_t b){} void __sanitizer_cov_trace_cmp8(uint64_t a,uint64_t b){}
void __sanitizer_cov_trace_const_cmp1(uint8_t a,uint8_t b){} void __sanitizer_cov_trace_const_cmp2(uint16_t a,uint16_t b){} void __sanitizer_cov_trace_const_cmp4(uint32_t a,uint32_t b){} void __sanitizer_cov_trace_const_cmp8(uint64_t a,uint64_t b){}
void __sanitizer_cov_trace_switch(uint64_t a,uint64_t*b){}
'''
def cover(o, w, vs):
    w = Path(w); (w / 'cov.c').write_text(COV); drv = w / 'drv_cover.c'; drv.write_text(oracle.generate(o['contract'], 'kc_' + oracle.ENTRY + FN))
    cl = oracle.Closure(U, rec, w); cl.names, cl.shims, cl.traps = list(o['units']), list(o['shims']), list(o['traps']); cl.expose = tuple(o['expose']) if o.get('expose') else None
    if cl.expose and isinstance(cl.expose[1], list): cl.expose = (cl.expose[0], cl.expose[1])
    ok, und, err = oracle.link(U, cl.objects('walk'), [*oracle.linkflags(o['contract']), *([] if (o['contract'].get('walked') or {}).get('user') else ['-Wl,-z,start-stop-gc']), '-Wl,--unresolved-symbols=ignore-all', drv, w / 'cov.c', w / 'shim.c'], w / 'drv_cover', w, 'plain')
    if not ok: sys.exit(err[-800:])
    vec = w / 'cover.bin'; vec.write_bytes(vectors.pack(vs)); seen = w / 'seen.bin'; seen.unlink(missing_ok=True)
    out = oracle.run_driver(w / 'drv_cover', vec, w / 'cover.out', len(vs), env=dict(os.environ, SEEN=str(seen)))
    hit = {x for x in __import__('array').array('Q', seen.read_bytes()) if x}
    st = static_sites(w / 'drv_cover'); d = dead.dead(w / 'drv_cover', st); st = {a: f for a, f in st.items() if a not in d}
    S = Lines(w / 'drv_cover'); tag = lambda a: '%s:%d' % next(((f[0], f[2]) for f in S(a, True) if f[2]), ('?', 0))
    return sorted(tag(a) for a in st if a in hit), sorted(tag(a) for a in st if a not in hit), out
if __name__ == '__main__':
    o = json.load(open(W / 'oracle.json')); w = sorted(W.glob('walk1.*'), key=lambda p: p.stat().st_mtime)[-1]
    allv = [bytes.fromhex(v) for v in o['tune']]; good = [v for v, e in zip(allv, o['tune_expected']) if e != '~']
    for name, vs in (('all inputs', allv), ('only inputs that count', good)):
        h, m, out = cover(o, w, vs); print(name, len(vs), ':', len(h), 'of', len(h) + len(m), 'places; not run:', m)
