# SPDX-License-Identifier: GPL-2.0-only
"""Typed expansion of the Linux lib/math/lcm.c translation unit. No agent inputs."""
import math,random,hashlib,json
from pathlib import Path

ORIGINAL='28e70a2845b53d2c693da9154b23cf7db3fde34de4d6fb743e45c1746aed178c'
TARGETS=('lcm','lcm_not_zero')
COUNT=2048
MASK=(1<<64)-1

def identities(data):
    out={}
    for name in TARGETS:
        matches=[tuple(r) for r in data['originals'] if tuple(r[1:])==('lib/math/lcm.o',name) and r[0]=='/work/linux-7.3.8/lib/math/lcm.c']
        if len(matches)==1:out[name]=matches[0]
    return out

def vectors():
    limits=[0,1,2,3,7,8,9,15,16,255,256,65535,65536,1<<32,(1<<63)-1,1<<63,MASK-1,MASK]
    pairs=[(x,y) for x in limits for y in limits];rng=random.Random(738)
    pairs.extend((rng.getrandbits(64),rng.getrandbits(64)) for _ in range(COUNT-len(pairs)))
    for a,b in pairs:
        v=math.lcm(a,b)&MASK
        yield a,b,v,v or b or a

def rust(name):
    if name not in TARGETS:raise ValueError('Unknown conversion')
    early='if b == 0 { return a; }' if name==TARGETS[1] else ''
    fallback='if v == 0 { b } else { v }' if name==TARGETS[1] else 'v'
    return '''// SPDX-License-Identifier: GPL-2.0-only
//! Linux lib/math/lcm.c semantics, including unsigned overflow.
/// Return the selected least common multiple variant for two unsigned longs.
#[unsafe(export_name = "'''+name+'''")]
pub extern "C" fn converted(a: u64, b: u64) -> u64 {
'''+('    '+early+'\n' if early else '')+'''    let mut x = a;
    let mut y = b;
    while y != 0 {
        let rem = x % y;
        x = y;
        y = rem;
    }
    let v = if x != 0 { (a / x).wrapping_mul(b) } else { 0 };
    '''+fallback+'''
}
'''

def harness():
    cases=',\n'.join('{%dUL,%dUL,%dUL,%dUL}'%v for v in vectors())
    return '''// SPDX-License-Identifier: GPL-2.0-only
static const unsigned long extra_cases[][4] = {
'''+cases+'''
};
static int check_extra(void)
{
    unsigned int i;
    for (i=0; i<2048; i++) {
        const unsigned long *p=extra_cases[i];
        if (lcm(p[0],p[1]) != p[2] || lcm_not_zero(p[0],p[1]) != p[3])
            return 1;
    }
    return 0;
}
'''

def replace(path,old,new):
    s=path.read_text()
    if s.count(old)!=1:raise ValueError('Unexpected input '+path.name+' '+old)
    path.write_text(s.replace(old,new))

def stage_recipe(root,stage):
    if stage not in (6,7):raise ValueError('Unexpected scalar stage')
    names=TARGETS[:stage-5];objs=['foundry_'+n+'.o' for n in names]
    for n in names:(root/(n+'.rs')).write_text(rust(n))
    for path in ('native.sh','recipe.sh'):replace(root/path,'3|4|5)',str(stage)+')')
    gate=root/'foundry_gate.py';replace(gate,"'foundry_crc7_be.o')","'foundry_crc7_be.o',"+','.join(map(repr,objs))+")")
    audit=root/'audit.py'
    replace(audit,'stage in (3,4,5)','stage == '+str(stage))
    replace(audit,"'crc7_be'][:stage]","'crc7_be',"+','.join(map(repr,names))+'][:stage]')
    replace(audit,"    for name in ('int_pow'", "    if 'check_extra' in syms(image):probe+=read('objdump','-dw','--disassemble=check_extra',image)\n    for name in ('lcm','lcm_not_zero','int_pow'")
    replace(audit,"        save('members.json',members)","        need(('lib/math/lcm.o' in members)==(arm=='reference'),'C translation unit membership')\n        save('members.json',members)")
    k=root/'foundry/Kbuild';replace(k,'obj-y += foundry_math.o foundry_exports.o','obj-y := $(filter-out lcm.o,$(obj-y))\nobj-y += foundry_math.o foundry_exports.o '+' '.join(objs)+(' foundry_remainder.o' if stage==6 else ''))
    replace(k,'$(obj)/foundry_math.o ', ' '.join('$(obj)/'+o for o in objs)+' $(obj)/foundry_math.o ')
    # The inherited Kbuild conditions still select both CRC replacements.
    recipe=root/'recipe.sh';replace(recipe,'FOUNDRY_STAGE="$stage"','FOUNDRY_STAGE=5')
    replace(recipe,'for n in crc16 crc7_be;','for n in crc16 crc7_be '+' '.join(names)+';')
    replace(recipe,'lib/math/foundry_crc7_be.o)','lib/math/foundry_crc7_be.o '+' '.join('lib/math/'+o for o in objs)+')')
    replace(recipe,'"check-$arm" 5','"check-$arm" "$stage"')
    replace(recipe,'# Keep exported symbols', '''echo "'''+ORIGINAL+'''  $t/lib/math/lcm.c" | sha256sum -c -
echo '#include <linux/lcm.h>' >> "$t/lib/math/foundry_exports.c"
'''+''.join('echo "EXPORT_SYMBOL_GPL('+n+');" >> "$t/lib/math/foundry_exports.c"\n' for n in names)+('''sed '/^unsigned long lcm(/,/^EXPORT_SYMBOL_GPL(lcm);/d' "$t/lib/math/lcm.c" > "$t/lib/math/foundry_remainder.c"
''' if stage==6 else '')+'# Keep exported symbols')
    probe=root/'foundry/probe.c'
    replace(probe,'#include "crc_probe.h"','#include "crc_probe.h"\n#include <linux/lcm.h>\n'+harness())
    replace(probe,'if (check_upstream_vectors()',r'''if (check_extra())
        goto failed;
    pr_info("KF LCM=2048 LCM_NOT_ZERO=2048 PASS\n");
    if (check_upstream_vectors()''')
    (root/'extra-test.c').write_text('''#include <stdint.h>
unsigned long lcm(unsigned long,unsigned long), lcm_not_zero(unsigned long,unsigned long);
'''+harness()+'int main(void){return check_extra();}\n')
    with (root/'check.sh').open('a') as f:
        f.write('''sed -e '/^#include/d' -e '/^EXPORT_/d' "$linux/lib/math/lcm.c" > stock.c
printf 'static inline unsigned long gcd(unsigned long x,unsigned long y){while(y){unsigned long t=x%%y;x=y;y=t;}return x;}\n' > dep.c
gcc -Werror -Wall -O2 -include dep.c "$src/extra-test.c" stock.c -o stock
./stock
'''+''.join('rustc --edition=2021 --crate-type=lib --emit=obj -C panic=abort -C overflow-checks=yes -O "$src/'+n+'.rs" -o '+n+'.o\n' for n in names)+('''sed '/^unsigned long lcm(/,/^}/d' stock.c > remainder.c
printf 'unsigned long lcm(unsigned long,unsigned long);\n' > decl.h
gcc -Werror -Wall -O2 -include decl.h -c remainder.c -o rem.o
''' if stage==6 else '')+'gcc -Werror -Wall -O2 "$src/extra-test.c" '+' '.join(n+'.o' for n in names)+(' rem.o' if stage==6 else '')+' -o converted\n./converted\n')

def extend_verifier(src):
    """Adapt the pinned private builder during staging. Earlier build contracts stay readable."""
    file=src/'forge_build.py'
    replace(file,"HEX=r'",'from expansion import TARGETS\nHELPERS.extend(TARGETS)\nHEX=r\'')
    replace(file,"'foundry_crc7_be.o':['crc7_be']}","'foundry_crc7_be.o':['crc7_be'],**{'foundry_'+n+'.o':[n] for n in TARGETS}}")
    replace(file,"stage in (3,4,5)","stage in range(3,len(HELPERS)+1)")
    replace(file,"+HELPERS[3:]","+HELPERS[3:max(stage,5)]")
    replace(file,"objects+=['foundry_bbp','foundry_crc16','foundry_crc7_be']","objects+=['foundry_bbp']+['foundry_'+n for n in HELPERS[3:max(stage,5)]]")
    replace(file,"total<384*1024**2 and i<300", "total<384*1024**2 and i<416")
    replace(src/'turn_evidence.py',"'foundry_crc16.o','foundry_crc7_be.o']", "'foundry_crc16.o','foundry_crc7_be.o']+['foundry_'+n+'.o' for n in kit.HELPERS[5:result['stage']]]")

def confirm_markers(text):
    marker='KF LCM=2048 LCM_NOT_ZERO=2048 PASS'
    if text.count('KF LCM=')!=1 or sum(line.endswith(marker) for line in text.replace('\r','').splitlines())!=1:
        raise ValueError('LCM probe missing, repeated or incorrect')
    return marker

def map_recipe(recipe):
    import shutil
    shutil.copyfile(Path(__file__).with_name('collect_map.py'),recipe/'collect.py')
    replace(recipe/'native.sh','bash /pilot/recipe.sh', '''sed -i '/if .*generate_map.*then/c\\if true; then' linux-7.3.8/scripts/link-vmlinux.sh
bash /pilot/recipe.sh''')
    call='        python3 -I -B "$pilot"/audit.py "$b" "$d" "$arm" "$stage"'
    replace(recipe/'recipe.sh',call,call+'''
        if [[ $trial == 1 && $arm == reference ]];then
            gzip -c "$b/vmlinux.map" >out/vmlinux.map.gz
            python3 -B "$pilot/collect.py" "$b" "$PWD/out"
        fi''')

def census(out,r):
    import inventory,linkmap,gzip,checks
    from host import sha,atomic
    from turn_packet import need,pack
    elf=out/'1/reference/vmlinux';ref=json.loads((out/'1/reference/linked.json').read_text())
    need(sha(elf)==ref['vmlinux'] and ref['image']==r['images']['reference'],'Unbound reference')
    with gzip.open(out/'linked.jsonl.gz','rt') as f:records=[json.loads(line) for line in f]
    with gzip.open(out/'vmlinux.map.gz','rt') as f:bases=linkmap.sections(f.read())
    key=inventory.identity(r);data=dict(key=key,elf=sha(elf),**linkmap.resolve(records,bases))
    need(len(identities(data))==2 and set(r['linked'])==set(inventory.PILOT)|set(TARGETS[:r['stage']-5]),'Unexpected scalar identity')
    for name in r['linked']:
        for arm in ('candidate','corrected'):checks.linked_body(out,name,arm)
    path=inventory.cache(key);body=pack(data)
    if path.exists():need(path.read_text()==body,'Reference inventory conflict')
    else:atomic(path,body)
    return sha(path)

def queue(c,rows):
    import inventory,forge_build,turns
    from turn_packet import ledger_receipt,digest,pack
    r=c['result'];path=inventory.cache(inventory.identity(r));eligible=[];blocked=[]
    if not path.is_file():return dict(eligible=[],blocked=[dict(target=n,reason='Missing reference map') for n in TARGETS],exhausted=0)
    data=json.loads(path.read_text());inventory.credit(data,inventory.identity(r),r['linked']);known=identities(data)
    import cycle
    quarantine=cycle.CURRENT.with_name('quarantine-'+c['id']+'.json')
    prior=set(TARGETS) if quarantine.exists() else set()
    for row in rows[c['row']:]:
        if row.get('type')!='work':continue
        audit=(ledger_receipt(turns.ROOT,row) or {}).get('cycle',{})
        if audit.get('previous')==c['id'] and audit.get('action')=='convert' and audit.get('status') in ('blocked','held'):prior.add(audit.get('target'))
    for i,name in enumerate(TARGETS):
        if name in r['linked']:continue
        if name not in known or name in prior or set(r['linked'])!=set(inventory.PILOT)|set(TARGETS[:i]):
            blocked.append(dict(target=name,reason='Prior failure' if name in prior else 'Missing dependency or ambiguous identity'));continue
        item=dict(target=name,requires=c['id'],stage=i+6,original=list(known[name]),abi='unsigned long (unsigned long, unsigned long)',source=ORIGINAL,
                  implementation=digest(rust(name).encode()),vectors=digest(harness().encode()),evidence=r['manifest'])
        eligible.append(dict(item,id=digest(pack(item).encode())))
    return dict(eligible=eligible,blocked=blocked,exhausted=len(TARGETS)-len(eligible)-len(blocked))

def retained(identity):
    from host import STORE,demand
    import re
    demand(re.fullmatch('[a-f0-9]{64}',identity),'Invalid retained ID')
    folder=STORE/'cycle/retained'/identity
    demand(folder.resolve()==folder,'Retained folder redirected')
    return folder

def verify_retained(root,identity):
    """Recompute a capped RAM build's identity, including all approved recipe inputs."""
    import tempfile,shutil,forge_build as kit,turn_evidence,inventory
    from host import demand,sha
    doc=kit.read(root/'validated.json');r=doc['result'];stage=r['stage']
    demand(stage in (6,7) and r['source']==kit.PIN and r['recipe']==kit.version(),'Private builder changed')
    inputs=kit.pilot_hashes(root/'pilot')
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/'pilot';shutil.copytree(kit.PILOT,p);stage_recipe(p,stage)
        # tools/ram supplies the link-map switch in the isolated shell.
        native=kit.hashval((p/'native.sh').read_text())
        map_recipe(p);expected=kit.pilot_hashes(p)
        if kit.hashval((root/'pilot/native.sh').read_text())==native:expected['native.sh']=inputs['native.sh']
        demand(expected==inputs,'Unexpected private recipe')
    demand(identity==doc['id']==kit.hashval(dict(result=r,inputs=inputs)),'Staged identity changed')
    out=root/'out';proof=kit.verify_build(out,stage)
    demand(all(r[k]==v for k,v in proof.items()),'Retained evidence changed')
    turn_evidence.summary(out,r)
    inv=root/'cycle'/inventory.cache(inventory.identity(r)).name
    demand(sha(kit.checked(inv))==r['inventory'],'Retained census changed')
    return dict(build=identity,tag=identity,config=r['config'],images=r['images'],helpers=r['linked'],rows=[],manifest=r['manifest'],retained=True)

def reuse(folder,stage,previous):
    """Reuse immutable compiler outputs only. Every integrated build needs its own probe job."""
    from host import STORE,demand
    import forge_build as kit,shutil,re
    if previous['edits']:return None
    for path in sorted((STORE/'cycle/retained').glob('*')):
        if not re.fullmatch('[0-9a-f]{64}',path.name):continue
        root=retained(path.name);result=kit.read(root/'validated.json')['result']
        if result['stage']!=stage or any(result[k]!=previous['result'][k] for k in ('config','flags','source','recipe')):continue
        verify_retained(root,path.name)
        demand(not any(p.is_symlink() for p in (root/'out').rglob('*')),'Redirected retained evidence')
        actual=kit.pilot_hashes(root/'pilot');expected=kit.pilot_hashes(folder/'pilot')
        demand(all(k=='native.sh' or expected.get(k)==actual.get(k) for k in actual.keys()|expected.keys()),'Different compiler inputs')
        shutil.copytree(root/'out',folder/'out');shutil.copyfile(kit.checked(root/'build.log'),folder/'build.log')
        proof=kit.verify_build(folder/'out',stage)
        demand(all(result[k]==v for k,v in proof.items()),'Changed copied build')
        return path.name,result
