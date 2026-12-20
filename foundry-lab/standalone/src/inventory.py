"""Offline census. Call freeze only in the matching, complete reference Kbuild tree."""
from pathlib import Path
from collections import defaultdict
import json,re,subprocess
from host import STORE,sha,atomic
from turn_packet import digest,pack,need

PILOT={'int_pow':'lib/math/int_pow.o','int_sqrt':'lib/math/int_sqrt.o',
       'num_digits':'arch/x86/lib/misc.o','crc16':'lib/crc/crc16.o','crc7_be':'lib/crc/crc7.o'}

def identity(r):
    return dict(source=r['source'],arch='x86_64',config=r['config'],flags=r['flags'],
                compiler=r['reader']['rustc_sha256'],reference=r['images']['reference'],schema=1)

def cache(key):return STORE/'cycle'/('inventory-'+digest(pack(key).encode())+'.json')

def functions(path):
    text=subprocess.check_output(['/usr/bin/readelf','-Ws',str(path)],text=True)
    for line in text.splitlines():
        cols=line.split()
        if len(cols)==8 and cols[3]=='FUNC' and cols[6].isdigit() and int(cols[2],0)>0:
            yield cols[7],(cols[6],int(cols[1],16))

def join(objects,final):
    # Resolve local names only if the link preserves every instance. Otherwise
    # a source-resolved map is required to choose which object survived.
    origins=defaultdict(set); aliases=defaultdict(set); addresses=defaultdict(set)
    for obj,src,symbols in objects:
        for name,pos in symbols:
            origins[name].add((obj,src,pos));aliases[obj,src,pos].add(name)
    for name,pos in final:addresses[name].add(pos)
    counted=set();targets={}
    def original(name):return re.sub(r'\.(?:isra|constprop|part|cold|llvm)(?:\..*)?$','',name)
    clones={(obj,src,original(n)) for (obj,src,_),names in aliases.items() for n in names if original(n)!=n}
    for (obj,src,pos),names in aliases.items():
        live=[n for n in names if n in addresses]
        if not live:continue
        need(all(len(origins[n])==len(addresses[n]) for n in live),'Ambiguous local symbol · link map required')
        canonical=min(live,key=lambda n:(n not in PILOT,(obj,src,n) not in clones,len(n),n))
        canonical=original(canonical)
        key=(src,obj,canonical);counted.add(key)
        for name in names:
            if PILOT.get(name)==obj:targets[name]=key
    need(set(targets)==set(PILOT),'Missing original pilot symbols')
    return dict(originals=sorted(counted),targets=targets)

def freeze(tree,result):
    tree=tree.resolve();key=identity(result);elf=tree/'vmlinux'
    need(sha(tree/'.config')==key['config'] and sha(tree/'arch/x86/boot/bzImage')==key['reference'],'Wrong reference build')
    need('X86-64' in subprocess.check_output(['/usr/bin/readelf','-h',elf],text=True,env={'LC_ALL':'C'}),'Wrong architecture')
    objects=[];seen=set()
    for archive in ('vmlinux.a','arch/x86/lib/lib.a'):
        for name in subprocess.check_output(['/usr/bin/ar','t',archive],cwd=tree,text=True).splitlines():
            path=(tree/name).resolve();obj=str(path.relative_to(tree))
            if obj in seen or path.stem.startswith('foundry_'):continue
            seen.add(obj)
            cmd=path.with_name('.'+path.name+'.cmd')
            if not cmd.exists() and name.endswith('.pi.o'):cmd=cmd.with_name(cmd.name.replace('.pi.o.cmd','.o.cmd'))
            match=re.search(r'^source_.*? := (.+)$',cmd.read_text(),re.M)
            need(match,'Missing Kbuild source mapping for '+obj)
            src=match[1]
            if src.endswith('.c'):objects.append((obj,src,list(functions(path))))
    data=dict(key=key,elf=sha(elf),**join(objects,functions(elf)))
    dest=cache(key);body=pack(data)
    if dest.exists():need(dest.read_text()==body,'Conflicting frozen inventory')
    else:atomic(dest,body)
    return dest

def credit(data,key,linked,mappings=()):
    need(data['key']==key and set(data['targets'])==set(PILOT),'Incompatible reference inventory')
    originals={tuple(v) for v in data['originals']}
    need(len(originals)==len(data['originals']) and all(tuple(v) in originals and v[1]==PILOT[k] for k,v in data['targets'].items()),'Invalid inventory')
    verified={tuple(data['targets'][k]) for k in linked if k in PILOT}
    for row in mappings:
        original=tuple(row['original'])
        need(row['key']==key and original in originals and original[2]==row['name'] and
             set(row['arms'])=={'candidate','corrected'} and all(x['name']==row['name'] and x['size']>0 and x['linked_sha256'] for x in row['arms'].values()),'Unverified mapping')
        if row['name'] in linked:verified.add(original)
    n=len(verified);d=len(originals)
    return dict(n=n,d=d,percent=format(100*n/d,'.7g'),reference=key['reference'])

def summary(c,linked):
    if not c:return dict(reason='Unavailable · no selected build')
    try:
        key=identity(c['result']);p=cache(key)
        if not p.is_file():return dict(reason='Unavailable · matching Kbuild function inventory missing')
        need(p.resolve()==p and p.stat().st_size<64000000,'Invalid inventory path')
        mappings=[]
        if set(linked)-PILOT.keys():
            import checks,cycle
            proof=checks.reconcile(c,cycle.published(c))
            need(not proof['gaps'],'Unbound extra mapping');mappings=proof['mappings']
        return credit(json.loads(p.read_text()),key,linked,mappings)
    except (OSError,ValueError,KeyError,TypeError,IndexError):return dict(reason='Unavailable · incompatible reference inventory')
