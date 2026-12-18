"""Resolve A and B in fresh O= paths on a diagnostic seed. No build or test credit."""
import sys,subprocess,json,hashlib,os,re,shutil
from pathlib import Path
env=dict(os.environ,ARCH='x86_64',LC_ALL='C',KBUILD_BUILD_TIMESTAMP='2026-12-06 00:00:00 UTC',KBUILD_BUILD_HOST='guest',KBUILD_BUILD_USER='foundry')
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):
    return {m[1]:m[2] for m in re.finditer(r'^CONFIG_(\w+)=(.*)$',p.read_text(),re.M)}
def main():
    if len(sys.argv)!=5:sys.exit('Use SOURCE_TREE SEED_CONFIG FRESH_OUT FRESH_REPORT')
    src,cfg,out,report=[Path(x).resolve() for x in sys.argv[1:]]
    out.mkdir();report.mkdir()
    base='DEBUG_KERNEL DEBUG_FS KALLSYMS EXPERT SMP PROVE_LOCKING DEBUG_ATOMIC_SLEEP DEBUG_LIST DEBUG_OBJECTS RUST RUST_DEBUG_ASSERTIONS RUST_OVERFLOW_CHECKS VMAP_STACK FTRACE FUNCTION_TRACER STACK_TRACER'.split()
    aset='KASAN KASAN_GENERIC KASAN_VMALLOC UBSAN UBSAN_BOUNDS UBSAN_SHIFT UBSAN_INTEGER_WRAP UBSAN_BOOL UBSAN_ENUM UBSAN_DIV_ZERO KFENCE DEBUG_KMEMLEAK'.split()
    files=['init/Kconfig','arch/x86/include/asm/page_64_types.h','lib/Kconfig.debug','lib/Kconfig.ubsan','lib/Kconfig.kcsan','lib/Kconfig.kasan','mm/Kconfig.debug','lib/Kconfig.kfence','kernel/trace/Kconfig','arch/Kconfig']
    for name in files:
        shutil.copyfile(src/name,report/(name.replace('/','__')+'.txt'))
    results={}
    for arm in ('A','B'):
        obj=out/arm;obj.mkdir()
        dest=obj/'.config';shutil.copyfile(cfg,dest)
        req=base+(aset if arm=='A' else ['KCSAN'])
        off=['SLUB_TINY','KCSAN'] if arm=='A' else ['SLUB_TINY','KASAN']
        args=[x for k in req for x in ['-e',k]]+[x for k in off for x in ['-d',k]]
        subprocess.run([src/'scripts/config','--file',dest,*args],env=env,check=True)
        shutil.copyfile(dest,report/(arm+'.requested'))
        subprocess.run(['make','-s','-j1','-C',src,'O='+str(obj),'olddefconfig'],env=env,check=True)
        v=load(dest);shutil.copyfile(dest,report/(arm+'.effective'))
        missing=[k for k in req if v.get(k)!='y']
        conflicts=[k for k in off if v.get(k)=='y']
        results[arm]=dict(requested_y=req,intentionally_separate=off,unmet=missing,conflicts=conflicts,enabled=[k for k in req if v.get(k)=='y'],config=h(dest),compiler=v['CC_VERSION_TEXT'],rustc=v.get('RUSTC_VERSION'),stack_bytes_from_x86_64_4k=4096<<(2+int(v.get('KASAN')=='y')),runtime='NOT RUN',eligible=not(missing or conflicts))
        print(arm,h(dest),'unmet',missing,'conflicts',conflicts,flush=True)
    (report/'resolution.json').write_text(json.dumps(dict(seed=h(cfg),variants=results),indent=2)+'\n')
    if not all(x['eligible'] for x in results.values()):sys.exit(3)
if __name__=='__main__':main()
