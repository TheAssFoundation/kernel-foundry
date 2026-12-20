"""Resolve GNU ld map addresses against the matching reference ELF and Kbuild receipts."""
import gzip,json,re,sys
from collections import Counter,defaultdict
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'src'))
import inventory as inv
from turn_packet import need,pack

def sections(text):
    need('Linker script and memory map' in text,'Missing final link map')
    result=defaultdict(set)
    for sec,addr,size,obj in re.findall(r'^ (\.\S+)\s+(0x[0-9a-f]+)\s+(0x[0-9a-f]+) (\S+\.o)$',text.split('Linker script and memory map',1)[1],re.M):
        if int(size,16):result[obj,sec].add((int(addr,16),int(size,16)))
    return result

def symbols(lines):
    for line in lines:
        c=line.split()
        if len(c)==8 and c[3]=='FUNC' and c[6].isdigit() and int(c[2],0)>0:
            yield c[-1],int(c[1],16),c[6],c[4]

def resolve(records,bases):
    need(records[-1][:2]==['final','vmlinux'],'No final ELF')
    final={(n,v) for n,v,_,_ in symbols(records[-1][-1])}
    objects=[];matched=set();counts=Counter();missing=[];seen=set()
    for archive,obj,cmd,lines in records[:-1]:
        need(archive in ('vmlinux.a','arch/x86/lib/lib.a') and obj not in seen,'Unexpected archive or duplicate object')
        seen.add(obj);source_obj=obj
        if obj.endswith('.pi.o'):
            source_obj=obj[:-5]+'.o'
            need(' '.join(cmd[0].split()).endswith('objcopy --prefix-symbols=__pi_ '+source_obj+' '+obj),'Unknown PI transform')
        prefix='source_'+source_obj+' := '
        need(cmd[-1].startswith(prefix),'Missing source '+obj)
        src=cmd[-1][len(prefix):]
        if not src.endswith('.c') or Path(obj).stem.startswith('foundry_'):continue
        secs=dict(re.findall(r'^\s*\[\s*(\d+)\]\s+(\S+)', '\n'.join(lines),re.M))
        live=[]
        for name,offset,idx,bind in symbols(lines):
            if name.startswith(('__pfx_','__pi___pfx_')):counts['prefix']+=1;continue
            candidates=bases[obj,secs[idx]]
            addrs={base+offset for base,size in candidates if offset<size and (name,base+offset) in final}
            if not addrs:
                counts['unlinked '+bind]+=1
                if bind!='WEAK':missing.append((obj,secs[idx],name))
                continue
            need(len(addrs)==1,'Ambiguous location '+obj+' '+name)
            addr=addrs.pop();live.append((name,(idx,offset)));matched.add((name,addr))
        objects.append((obj,src,live))
    print('C objects',len(objects),'matched',len(matched),'exclusions',dict(counts),'unmatched sample',missing[:6])
    need(not missing,'Unresolved nonweak symbols')
    return inv.join(objects,matched)

if __name__=='__main__':
    d=Path(sys.argv[1]);r=json.loads((d/'active.json').read_text())['result'];key=inv.identity(r)
    hashes={name:h for h,name in re.findall(r'^([\da-f]{64})  (\S+)$',(d/'mapbuild.log').read_text(),re.M)}
    need(hashes['b/.config']==key['config'] and hashes['b/arch/x86/boot/bzImage']==key['reference'] and hashes['out/rustc.txt']==key['compiler'],'Incompatible image')
    with gzip.open(d/'linked.jsonl.gz','rt') as f:records=[json.loads(line) for line in f]
    with gzip.open(d/'vmlinux.map.gz','rt') as f:bases=sections(f.read())
    data=dict(key=key,elf=hashes['b/vmlinux'],**resolve(records,bases))
    print(inv.credit(data,key,r['linked']))
    dest=d/inv.cache(key).name
    if dest.exists():need(dest.read_text()==pack(data),'Existing inventory differs')
    else:dest.write_text(pack(data))
