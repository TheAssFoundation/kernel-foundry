"""As-built archive input census. The unit is an input object, not a C function."""
from pathlib import Path as P
import sys,json,hashlib,subprocess as sp,shutil,re,collections,csv,math
proof=P(__file__).resolve().parents[1]/'proof'
d=P(sys.argv[1]).resolve();build=d/'build'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(name,v):(proof/name).write_text(json.dumps(v,indent=2)+'\n')
def digest():
    x=0x5a32419b;acc=0;mod=1<<64
    for i in range(262144):
        x=(x*6364136223846793005+1442695040888963407)%mod
        acc=(acc+pow(x,i&63,mod))%mod
        acc^=math.isqrt(x)
        acc=(acc+len(str(x&0x7fffffff)))%mod
    return f'{acc:016x}'
pi=P(sys.argv[2]).read_text().replace('.','').strip()[:129]
assert len(pi)==129 and pi.isdecimal()
save('oracle.json',dict(pi=pi,digest=digest(),source='GMP reference and exact Python integer digest'))
counts=collections.Counter()
with (proof/'members.csv').open('w') as f:
    writer=csv.writer(f);writer.writerow(['object','language','source'])
    for obj in sp.check_output(['ar','t','vmlinux.a'],text=True,cwd=build).splitlines():
        p=build/obj
        path=p.with_name('.'+p.name+'.cmd')
        src='';label='unknown'
        if obj.endswith('/foundry_math.o'):label='Rust';src='foundry/candidate.rs or corrected.rs'
        elif obj.endswith('/foundry_bbp.o'):label='Rust diagnostic';src='bbp.rs'
        elif path.is_file():
            m=re.search('^source_.*? := (.+)$',path.read_text(),re.M)
            if not m and obj.endswith(".pi.o") and "objcopy --prefix-symbols" in path.read_text():
                other=path.with_name(path.name.replace(".pi.o.cmd",".o.cmd"))
                m=re.search("^source_.*? := (.+)$",other.read_text(),re.M)
            if m:
                src=m[1].replace(str(d/'linux-7.3.8')+'/','').replace(str(build)+'/','')
                label={'.S':'assembly','.s':'assembly','.c':'C','.rs':'Rust'}.get(P(src).suffix,'unknown')
        counts[label]+=1;writer.writerow([obj,label,src])
hashes={}
for arm in ['reference','candidate','corrected']:
    src=d/arm;dest=proof/arm;dest.mkdir(exist_ok=True)
    for filename in ['linked.json','hashes','all.members','probe.dis','int_pow.dis','int_sqrt.dis','num_digits.dis','kf_bbp.dis']:
        shutil.copyfile(src/filename,dest/filename)
    assert sha(src/'foundry_probe.o')==sha(d/'reference/foundry_probe.o')
    assert sha(src/'.config')==sha(d/'reference/.config')
    hashes[arm]=sha(d/(arm+'.bzImage'))
shutil.copyfile(d/'reference/.config',proof/'kernel.config')
shutil.copyfile(d/'outer/.config',proof/'outer.config')
save('coverage.json',dict(release='7.3.8-kf-pair',scope='x86-64 diagnostic build only',rust=[v['name'] for v in json.loads((proof/'corrected/linked.json').read_text())['rust'] if v['name']!='kf_bbp'],archives=dict(counts),members=sum(counts.values()),complete=False,images=hashes,config=sha(proof/'kernel.config'),probe=sha(d/'reference/foundry_probe.o'),promotion='HOLD',inputs='vmlinux.a of corrected build. Does not count all kernel source, modules, separate archives or inlined functions.'))
print(counts)
