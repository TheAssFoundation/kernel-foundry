"""Offline two-case TRACTOR harness. Run inside tools/ram. See Pilot.md."""
import ctypes as ct, hashlib, json, os, shutil, subprocess as sp, sys, tempfile
from pathlib import Path
from score import inventory, reduce_run

REV='37960ee08a7c644ee66e29855eca33903f702e67'
here=Path(__file__).resolve().parent
work=Path(os.environ['FOUNDRY_WORK']); tool=Path(os.environ['C2RUST_TRANSPILE'])
assert work in Path.cwd().parents and sys.flags.optimize==0
store=here.parents[2]/'out/tractor'; corpus=store/REV
out=Path(tempfile.mkdtemp(prefix='pilot-',dir=store));print(out,flush=True)
expected,_,_=inventory('pilot');assert len(expected)==180
for p,(_,oid) in expected.items():
    b=(corpus/p).read_bytes();assert hashlib.sha1(b'blob %d\0'%len(b)+b).hexdigest()==oid

def run(*args):
    with (out/'commands.log').open('a') as log:
        print(' '.join(map(str,args)),file=log,flush=True)
        sp.run(args,stdout=log,stderr=sp.STDOUT,check=True,timeout=50)

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
for p in (tool,tool.parent/'kernel-foundry',Path('/usr/bin/gcc'),Path('/usr/bin/rustc')):
    print(p.name,digest(p),flush=True)
for case,folder in [('tu','B02_synthetic/tu_linkage'),('lines','B02_organic/lines_in_buffer_lib')]:
    shutil.copytree(corpus/'Public-Tests'/folder/'test_case',case)
paths=[Path('tu/src')/(name+'.c') for name in ('a','b','engine','lib')]+[Path('lines/src/lib.c')]
manifest=json.loads((here/'pilot-pins.json').read_text());assert all(digest(Path(name))==h for name,h in manifest.items() if not name.startswith("draft/"))
flags=['-std=gnu11','-O2','-fwrapv','-fPIC','-I','lines/include']
run('gcc',*flags,'-c','tu/src/main.c','tu/src/util.c');run('gcc',*flags,'main.o','util.o',*paths[:-1],'-o','ref')
run('gcc',*flags,'-shared',paths[-1],'-o','ref.so')
# Restrict Foundry reconstruction to supported scalar operations. The ABI adapter handles signed remainder.
body=paths[3].read_text().replace('#include "../include/api.h"','').replace('int target(','int bucket(').replace('code % 10','code')
Path('scalar.c').write_text(body+'\nunsigned long nextpos(unsigned long pos, unsigned long size){ if(pos<size) return pos+1; return pos; }\n')
run(tool.parent/'kernel-foundry','convert','proposal','scalar.c')
for p in ['scalar.c','proposal/candidate.rs','proposal/candidate.json','proposal/raw/0.rs']:
    shutil.copy2(p,out/Path(p).name)
raw=out/'draft';raw.mkdir()
for p in paths:
    run(tool,'--fail-on-error','--disable-refactoring','--disable-rustfmt','--emit-no-std','--emit-modules','--edition','2024',p,'--','-std=gnu11','-I',p.parent.parent/'include')
    dest=raw/('lines.rs' if p==paths[-1] else p.with_suffix('.rs').name);shutil.copyfile(p.with_suffix('.rs'),dest)
    assert digest(dest)==manifest['draft/'+dest.name]
lines=(raw/'lines.rs').read_text();step='if pos < bufferSize {\n            pos = pos.wrapping_add(1);\n        }';assert lines.count(step)==1
Path('lines.rs').write_text('unsafe extern "C" {fn nextpos(p:usize,n:usize)->usize;}\n'+lines.replace(step,'pos=nextpos(pos,bufferSize);'))
for name in ['a','b','engine']:shutil.copyfile(raw/(name+'.rs'),name+'.rs')
Path('staged.rs').write_text('''mod a; mod b; mod engine; mod lines;
unsafe extern "C" {fn bucket(x:i32)->i32;}
#[unsafe(no_mangle)] pub extern "C" fn target(x:i32)->i32 { unsafe{bucket(if x<0{x}else{x%10})} }
''')
for name in ('staged','direct'):
    extra=['proposal/candidate.o'] if name=='staged' else []
    run('rustc','--edition=2024','--crate-type=staticlib','-Cpanic=abort','-Copt-level=2','-Coverflow-checks=no','-Crelocation-model=pic',here/'direct.rs' if name=='direct' else 'staged.rs','-o',name+'.a')
    run('gcc',*flags,'main.o','util.o',name+'.a',*extra,'-ldl','-lpthread','-lm','-o',name)
    run('gcc',*flags,'-shared','-Wl,-u,UTIL_createLinePointers','util.o',name+'.a',*extra,'-ldl','-lpthread','-lm','-o',name+'.so')

def observe(name,x):
    if 'argv' in x:
        p=sp.run(['./'+name,*x['argv']],input=x['stdin'],capture_output=True,text=True,timeout=3)
        return [p.returncode,p.stdout,p.stderr],[x['rc'],x['stdout']['pattern'],x['stderr']['pattern']]
    i=x['lib_state_in'];n=i['buffer_size'];count=i['num_lines'];data=i['buffer'].encode().replace(b'\\0',b'\0')
    buf=ct.create_string_buffer(data,max(len(data),n)+1);start=ct.addressof(buf);before=bytes(buf)
    fun=ct.CDLL(str(Path(name+'.so').resolve())).UTIL_createLinePointers;fun.restype=ct.POINTER(ct.c_void_p);fun.argtypes=[ct.c_void_p,ct.c_size_t,ct.c_size_t]
    a=fun(buf,count,n);offsets=[];strings=[]
    if a:
        for k in range(count):
            pos=a[k]-start;assert 0<=pos<n;offsets.append(pos);strings.append(bytes(buf)[pos:].split(b'\0',1)[0].decode())
        ct.CDLL(None).free(ct.cast(a,ct.c_void_p))
    if before!=bytes(buf):
        first=next(k for k,(a,b) in enumerate(zip(before,bytes(buf))) if a!=b)
        assert name=='mutant' and first==1
    result=dict(i,returns=strings);result['buffer']=i['buffer'] if before==bytes(buf) else None
    return [result,offsets],[x['lib_state_out'],offsets]

reference={};all_rows={}
for name in ('ref','staged','direct'):
    rows=[]
    with (out/(name+'-raw.jsonl')).open('x') as rawlog:
        for p,(_,oid) in expected.items():
            actual,wanted=observe(name,json.loads((corpus/p).read_bytes()))
            if name=='ref':reference[p]=actual
            ok=actual==wanted and actual==reference[p]
            print(json.dumps(dict(path=p,actual=actual,expected=wanted,agrees_c=actual==reference[p])),file=rawlog)
            rows.append(dict(run=out.name+'-'+name,path=p,git_blob_oid=oid,verdict='pass' if ok else 'mismatch'))
    f=out/(name+'.jsonl');f.write_text(''.join(json.dumps(row)+'\n' for row in rows));all_rows[name]=rows
    report=reduce_run('pilot',f.read_text().splitlines());print(name,report['cases'],flush=True)
    sp.run([sys.executable,'-B',here/'score.py','pilot',f],stdout=(out/(name+'-score.json')).open('w'),check=True)
rows=all_rows['direct'];bad=list(rows);bad[0]=dict(rows[0],verdict='mismatch')
assert reduce_run('pilot',map(json.dumps,bad))['passed_cases']==1
try:reduce_run('pilot',map(json.dumps,rows[:-1]))
except ValueError as e:print('Rejected missing record',str(e)[:80])
else:raise AssertionError('accepted missing vector')
print('PASS pilot with negative controls')

# Held-out programs compare the full stack summary, RC and ordered VM traces.
# Preserve the ABI return pointers while mutating an input byte in the negative control.
import random
rng=random.Random(738)
observations=[]
for case in range(64):
    argv=['0',str(rng.randrange(1,80))]+[str(rng.choice([3,5,8])) for _ in range(9)]+['9','4','10']
    x=dict(argv=argv,stdin='',stdout={'pattern':''},stderr={'pattern':''},rc=0)
    values=[observe(name,x)[0] for name in ('ref','staged','direct')]
    assert values[0][0]==0 and values[0]==values[1]==values[2]
    observations.append(dict(argv=argv,outputs=values))
mutant=Path('lines/src/lib.c').read_text().replace('return linePointers;', 'buffer[1] ^= 1; return linePointers;')
Path('mutant.c').write_text(mutant);run('gcc',*flags,'-shared','mutant.c','-o','mutant.so')
for n in range(1,33):
    words=['x'*rng.randint(2,13) for _ in range(n)]
    data='\\0'.join(words+['']);state=dict(buffer=data,num_lines=n,buffer_size=sum(map(len,words))+n,returns=[])
    x=dict(lib_state_in=state,lib_state_out=dict(state,returns=words))
    values=[observe(name,x)[0] for name in ('ref','staged','direct','mutant')]
    assert values[0]==values[1]==values[2] and values[0][1]==values[3][1] and values[3][0]['buffer'] is None
    observations.append(dict(input=x,outputs=values))
(out/'held.json').write_text(json.dumps(observations))
print('64 VM traces, 32 buffers and 32 wrong-write rejections')
