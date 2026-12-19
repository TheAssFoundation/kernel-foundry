# SPDX-License-Identifier: GPL-2.0-only
"""Verify Rust code in the final vmlinux before starting an experiment."""
from pathlib import Path
from functools import lru_cache
import subprocess as sp, sys, json, re, hashlib, struct
import shutil,os,collections
image=Path('vmlinux')

def need(test,what):
    if not test: raise ValueError(what)
def read(*argv): return sp.check_output(argv,text=True)
def sha(b): return hashlib.sha256(b).hexdigest()
@lru_cache(None)
def sections(f):
    result={}
    for s in read("objdump","-h",f).splitlines():
        a=s.split()
        if len(a)>5 and a[0].isdigit():
            size,addr,off=[int(a[t],16) for t in [2,3,5]]
            result[a[1]]=(addr,size,off)
    return result
@lru_cache(None)
def syms(f):
    symbols={}
    for s in read('nm','-n','-S',f).splitlines():
        a=s.split()
        if len(a)==4 and a[2] in ('T','t'):
            symbols.setdefault(a[3],[]).append((int(a[0],16),int(a[1],16)))
    return symbols
def symbol(f,key):
    rows=syms(f).get(key,[])
    need(len(rows)==1,f'{f} {key} missing or ambiguous')
    return rows[0]
@lru_cache(None)
def sec(f,name):
    addr,size,off=sections(f)[name]
    with f.open('rb') as h: h.seek(off); data=h.read(size)
    need(len(data)==size,'short section')
    return addr,data
def at(f,addr,size):
    for key,(start,count,_) in sections(f).items():
        if start<=addr and addr+size<=start+count:
            return sec(f,key)[1][addr-start:addr-start+size]
    raise ValueError('address outside image')
def verify_obj(obj,section,key,linked):
    off,size=symbol(obj,key)
    raw=bytearray(sec(obj,section)[1][off:off+size])
    need(len(raw)==size>0, key+' object length')
    if linked:
        target,n=symbol(image,key)
        need(size==n,key+' length')
        code=at(image,target,n)
    before=sha(raw)
    resolved=[];used=set()
    for ln in read('objdump','-r','-j',section,obj).splitlines():
        if not re.match(r'^[0-9a-f]+\s+R_',ln):continue
        rel,kind,value=ln.split()
        i=int(rel,16)-off
        if i>=size or i+4<=0:continue
        hits=set(range(i,i+4))
        need(not hits.intersection(used),'overlapping relocations')
        used.update(hits)
        need(0<=i<=size-4 and raw[i:i+4]==bytes(4),'relocation bounds or contents')
        if kind=='R_X86_64_PLT32' and re.fullmatch(r'__x86_return_thunk-0x0*4',value):
            if linked:
                t=symbol(image,'__x86_return_thunk')[0]
                raw[i:i+4]=struct.pack('<i',t-(target+i+4))
        elif kind=='R_X86_64_32S' and value.startswith('.rodata'):
            label,_,delta=value.partition('+')
            need(label in sections(obj),'missing object table '+label)
            if linked:
                dest_addr=int.from_bytes(code[i:i+4],'little',signed=True) % (1<<64)
                table=sec(obj,label)[1]
                base=dest_addr-int(delta or '0',0)
                ro,buf=sec(image,'.rodata')
                need(0<=base-ro<len(buf) and table and buf[base-ro:base-ro+len(table)]==table,'square-root table mismatch')
                raw[i:i+4]=code[i:i+4]
        else:raise ValueError('unrecognized relocation '+ln)
        resolved.append([i,kind,value])
    need(any('__x86_return_thunk' in rel[2] for rel in resolved),'return mitigation '+key)
    if not linked:
        return dict(name=key,size=size,original_sha256=before,relocations=resolved)
    need(raw==code,key+' opcode mismatch')
    return dict(name=key,address=hex(target),size=n,original_sha256=before,linked_sha256=sha(code),relocations=resolved)
def h(p):return sha(Path(p).read_bytes())
def main(build,output,arm,stage):
    dest=Path(output).resolve()
    os.chdir(build)
    preflight=arm in ('check-candidate','check-corrected')
    need(arm in ('reference','candidate','corrected') or preflight,'unknown audit arm')
    need(stage in (3,4,5),'unknown audit stage')
    def save(key,data):(dest/key).write_text(json.dumps(data,indent=2,sort_keys=True)+'\n')
    expected=['int_pow','int_sqrt','num_digits','crc16','crc7_be'][:stage] if arm!='reference' else []
    objects={'foundry_bbp':['kf_bbp']}
    if expected:
        objects['foundry_math']=expected[:3]
        for k in expected[3:]:objects['foundry_'+k]=[k]
    if preflight:
        # CRC objects and the shared diagnostic are checked once per trial.
        if arm=='check-corrected':
            objects={'foundry_math':expected[:3]}
    else:
        need('.eh_frame' not in sections(image),'unexpected linked unwind information')
        members=read('ar','t','vmlinux.a').splitlines()
        members=[os.path.relpath(m) for m in members]
        arch=[os.path.relpath(m) for m in read('ar','t','arch/x86/lib/lib.a').splitlines()]
        census=collections.Counter()
        for key in members:
            o=Path(key)
            dep=o.with_name('.'+o.name+'.cmd')
            src=''
            if dep.is_file():
                match=re.search('^source_.*? := (.+)$',dep.read_text(),re.M)
                if match:src=match[1]
                elif o.name.endswith('.pi.o'):
                    other=dep.with_name(dep.name.replace('.pi.o.cmd','.o.cmd'))
                    if other.exists():
                        match=re.search('^source_.*? := (.+)$',other.read_text(),re.M)
                        if match:src=match[1]
            census[{'.c':'C','.rs':'Rust','.S':'assembly','.s':'assembly'}.get(Path(src).suffix,'unknown')]+=1
        for orig,key in [('lib/math/int_pow.o','int_pow'),('lib/math/int_sqrt.o','int_sqrt'),('arch/x86/lib/misc.o','num_digits'),('lib/crc/crc16.o','crc16'),('lib/crc/crc7.o','crc7_be')]:
            need((orig in (arch if key=='num_digits' else members))==(key not in expected),'stock membership '+orig)
        save('members.json',members)
    compiled=[];linked=[];flags=None
    for name,names in objects.items():
        obj=Path('lib/math/'+name+'.o')
        if not preflight:
            need(members.count(str(obj))==1,'archive membership '+name)
        receipt=Path(str(obj)+'.kbuild.json')
        meta=json.loads(receipt.read_bytes())
        need(meta['object_sha256']==h(obj) and meta['config_sha256']==h('.config') and
             all(h(k)==v for k,v in meta['files'].items()),'native input drift')
        cmd=obj.with_name('.'+obj.name+'.cmd')
        need(meta['cmd_sha256']==h(cmd),name+' changed Kbuild command')
        if flags is None:flags=meta['KBUILD_RUSTFLAGS']
        need(flags==meta['KBUILD_RUSTFLAGS'],'different Rust flags')
        for x in (obj,receipt,obj.with_name('.'+obj.name+'.cmd')):shutil.copyfile(x,dest/x.name)
        (dest/(name+'.reloc')).write_text(read('readelf','-Wrs',obj))
        dis=read('objdump','-dr',obj)
        (dest/(name+'.dis')).write_text(dis)
        bad=next((line for line in dis.splitlines()
                  if re.search(r'%(?:[xyz]mm|mm[0-7]|st\b)|\s(?:retq?|callq?)(?:\s|$)',line)),None)
        if bad:
            raise ValueError(f'{obj.name} unsupported instruction {bad.strip()}')
        globals=[l.split()[-1] for l in read('nm','-g','--defined-only',obj).splitlines() if l.strip() and not l.split()[-1].startswith('__pfx_')]
        need(sorted(globals)==sorted(names),f'{obj.name} expected exports {names}, got {globals}')
        need(set(l.split()[-1] for l in read('nm','-u',obj).splitlines() if l.strip())=={'__x86_return_thunk'},f'{obj.name} expected only __x86_return_thunk, got {read("nm","-u",obj)}')
        table=read('objdump','-t',obj)
        for k in names:
            secnames=[v.split()[-3] for v in table.splitlines() if v.split() and v.split()[-1]==k and ' F ' in v]
            need(len(secnames)==1,'function section '+k)
            result=verify_obj(obj,secnames[0],k,not preflight)
            if k!='kf_bbp':compiled.append(k)
            linked.append(result)
    if preflight:
        save('objects.json',dict(arm=arm,objects=linked,flags=flags,config=h('.config')))
        print('Checked prelink objects',arm,[(v['name'],v['size']) for v in linked])
        return
    probe=read('objdump','-dw','--disassemble=foundry_probe',image)
    # check_foundry_crc may be emitted out of line.
    if 'check_foundry_crc' in syms(image):
        probe+=read('objdump','-dw','--disassemble=check_foundry_crc',image)
    for name in ('int_pow','int_sqrt','num_digits','crc16','crc7_be'):
        symbol(image,name)
        need(re.search(r'\bcall\w*\s+[0-9a-f]+ <'+name+'>',probe),'missing probe call '+name)
    (dest/'probe.dis').write_text(probe)
    shutil.copyfile(image,dest/'vmlinux')
    shutil.copyfile('arch/x86/boot/bzImage',dest/'image.bzImage')
    save('linked.json',dict(arm=arm,vmlinux=h(image),image=h(dest/'image.bzImage'),config=h('.config'),probe=h('lib/math/foundry_probe.o'),
        members=len(members),archives=dict(census),compiled=compiled,rust=linked,flags=flags))
    print('Checked linked bodies',arm,compiled)

if __name__=='__main__':
    try:
        main(sys.argv[1],sys.argv[2],sys.argv[3],int(sys.argv[4]))
    except Exception as exc:
        raise SystemExit('HOLD · Rust audit · '+str(exc))
