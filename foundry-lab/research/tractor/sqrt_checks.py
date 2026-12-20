"""Bounded native and portable scalar replay in the Foundry RAM scope."""
import ctypes as c, hashlib, json, math, os, subprocess as sp
from pathlib import Path
assert Path(os.environ['FOUNDRY_WORK']) in Path.cwd().parents and __debug__
source=Path(os.environ['FOUNDRY_ROOT'])/'out/linux-7.3.8/build/lib/math/int_sqrt.i'
assert hashlib.sha256(source.read_bytes()).hexdigest()=='fb53fde059c64ef42f75c496068bd949ff8c7c4675d7d6d5c8178c40c216f36d'
s=source.read_text();s=s[s.rindex('unsigned long int_sqrt(unsigned long x)\n{'):].split('\n}',1)[0]+'\n}\n'
Path('ref.c').write_text('#define __fls(x) (63UL-__builtin_clzll(x))\n'+s)
r=(Path(__file__).resolve().parents[2]/'cycle/pilot/corrected.rs').read_text()
assert r.count('        root\n')==1
Path('mutant.rs').write_text(r.replace('        root\n','        root + u64::from(x == 4096)\n'))
Path('baseline.rs').write_text(r)
for name in ['baseline','mutant']:
    sp.run(['rustc','--edition=2024','--crate-type=lib','--emit=obj','-Cpanic=abort','-O',name+'.rs'],check=True)
    sp.run(['gcc','-shared',name+'.o','-o',name+'.so'],check=True)
sp.run(['gcc','-Wall','-Werror','-O2','-shared','-fPIC','ref.c','-o','ref.so'],check=True)
def load(name):
    f=c.CDLL('./'+name+'.so').int_sqrt; f.argtypes=[c.c_uint64]; f.restype=c.c_uint64;return f
ref,base,mut=map(load,['ref','baseline','mutant'])
inputs=list(range(65536))+[n*n+d for n in (256,257,65535,65536,2**31,2**32-1) for d in (-1,0,1)]+[2**64-1]
errors=[];oracle=[]
for i in inputs:
    a,b,d=ref(i),base(i),mut(i);assert a==b==math.isqrt(i)
    if a!=d:errors.append((i,a,d))
    oracle.append([str(i),str(a)])
assert errors==[(4096,64,65)];print('Native bounded replay',len(inputs),'mutant',errors,flush=True)
# LP64 operations require explicit 64-bit widths in the Wasm32 module.
Path('portable.c').write_text(Path('ref.c').read_text().replace('unsigned long','unsigned long long').replace('UL','ULL'))
# Use system clang with its matching library rather than the C2Rust frontend.
os.environ.pop('LD_LIBRARY_PATH',None)
sp.run(['clang','-O2','--target=wasm32','-nostdlib','-Wl,--no-entry','-Wl,--export=int_sqrt','portable.c','-o','check.wasm'],check=True)
Path('oracle.json').write_text(json.dumps(oracle))
sp.run(['node','-e',"const fs=require('fs');let m=new WebAssembly.Instance(new WebAssembly.Module(fs.readFileSync('check.wasm')));let n=0;for(let [x,y] of require('./oracle.json')){if(m.exports.int_sqrt(BigInt(x))!==BigInt(y))throw Error(x);n++}console.log('Wasm C replay',n)"],check=True)
