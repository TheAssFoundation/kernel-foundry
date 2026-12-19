# SPDX-License-Identifier: GPL-2.0-only
"""Verify Rust code in the final vmlinux before starting an experiment."""
from pathlib import Path
from functools import lru_cache
import subprocess as sp, sys, json, re, hashlib, struct
import shutil,os,collections,base64,time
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
            need(label in sections(obj) and 0<=int(delta or '0',0)<sections(obj)[label][1],'missing object table '+label)
            if linked:
                dest_addr=int.from_bytes(code[i:i+4],'little',signed=True) % (1<<64)
                table=sec(obj,label)[1]
                base=dest_addr-int(delta or '0',0)
                ro,buf=sec(image,'.rodata')
                need(0<=base-ro<len(buf) and table and buf[base-ro:base-ro+len(table)]==table,'square-root table mismatch')
                raw[i:i+4]=code[i:i+4]
        else:raise ValueError('unrecognized relocation '+ln)
        resolved.append([i,kind,value])
    need(any(rel[1]=='R_X86_64_PLT32' for rel in resolved),'return mitigation '+key)
    if not linked:
        return dict(name=key,size=size,original_sha256=before,relocations=resolved)
    need(raw==code,key+' opcode mismatch')
    return dict(name=key,address=hex(target),size=n,original_sha256=before,linked_sha256=sha(code),relocations=resolved)
def h(p):return sha(Path(p).read_bytes())
# Fixed set from the reviewed five-object sample. Never learn from an object
# being admitted. An unknown encoding or a new compiler spelling needs review.
ALLOWED=frozenset("""adc add and cmovae cmovb cmove cmovs cmp cmpl dec div imul inc
ja jae jb jbe je jmp jne jo lea mov movabs movb movl movzbl movzwl mul neg nop
or pop push sar setae setb seto shl shr sub test xor""".split())
OLD_DENY=re.compile(r'%(?:[xyz]mm|mm[0-7]|st\b)|\s(?:retq?|callq?)(?:\s|$)')
REGISTER=re.compile(r'%(?:[er]?(?:[abcd]x|[sb]p|[sd]i)|[abcd][lh]|[sb]pl|[sd]il|r(?:[89]|1[0-5])[bwd]?|rip)')
TARGET=re.compile(r'[0-9a-f]+(?: <[\w.$+-]+>)?')
THUNK='__x86_return_thunk'

def instructions(obj,dis):
    """Parse GNU objdump -drwz. Tile each code section and bind every thunk to its rel32 field."""
    lines=read('objdump','-h',obj).splitlines()
    code={}
    for hdr,flags in zip(lines,lines[1:]):
        if 'CODE' not in flags.split(', '):continue
        cols=hdr.split()
        need(len(cols)>=7 and cols[0].isdigit(),'invalid section header')
        name=cols[1]
        if int(cols[2],16):
            need(name not in code and int(cols[3],16)==0,'duplicate or non-relative code section')
            code[name]=sec(obj,name)[1]
    need(code,'no executable section')
    pos={}
    seen=set()
    counts=collections.Counter()
    section=None
    for line in dis.splitlines():
        if not line.strip():continue
        if section is None and re.fullmatch(re.escape(str(obj))+r':\s+file format elf64-x86-64',line.strip()):continue
        if section is None and re.fullmatch(re.escape('lib/math/'+obj.name)+r':\s+file format elf64-x86-64',line.strip()):continue
        m=re.fullmatch(r'Disassembly of section ([\w.$-]+):',line)
        if m:
            section=m[1]
            need(section in code and section not in pos,'unexpected disassembly section '+section)
            pos[section]=0
            continue
        need(section is not None,'unparsed disassembly header '+line[:100])
        if re.fullmatch(r'[0-9a-f]+ <[^<>]+>:',line):continue
        why='unsupported instruction '+line.strip()[:155]
        fields=line.strip().split('\t')
        need(len(fields) in (3,5) and re.fullmatch('[0-9a-f]+:',fields[0]) and
             re.fullmatch(r'(?:[0-9a-f]{2} +){0,14}[0-9a-f]{2}',fields[1].strip()),why)
        addr=int(fields[0][:-1],16)
        raw=bytes.fromhex(fields[1])
        end=addr+len(raw)
        need(addr==pos[section] and code[section][addr:end]==raw,'instruction coverage '+section+' '+fields[0])
        pos[section]=end
        words=fields[2].strip().split(None,1)
        prefix=''
        if words and words[0]=='cs':
            prefix='cs '
            words=words[1].split(None,1) if len(words)==2 else []
        need(words and words[0] in ALLOWED and not OLD_DENY.search(line),why)
        op=words[0]
        operands=words[1] if len(words)==2 else ''
        need(not prefix or op=='jmp',why)
        if op.startswith('j'):
            need(TARGET.fullmatch(operands),why)
        elif op=='nop':
            need(not operands,why)
        else:
            need(operands and re.fullmatch(r'[%$(),0-9a-z+-]+',operands) and
                 all(REGISTER.fullmatch(x) for x in re.findall(r'%[a-z0-9]*',operands)),why)
        if len(fields)==5:
            match=re.fullmatch(r' *([0-9a-f]+): (R_X86_64_PLT32|R_X86_64_32S)',fields[3])
            need(match,why)
            off=int(match[1],16)
            need(addr<=off<=end-4,why)
            if match[2]=='R_X86_64_PLT32':
                need(re.fullmatch(THUNK+r'-0x0*4',fields[4]) and op=='jmp' and off==end-4 and
                     raw==(b'\x2e' if prefix else b'')+b'\xe9'+bytes(4),'return thunk requires jmp rel32 '+line.strip())
                seen.add((section,off))
            else:
                need(fields[4].startswith('.rodata') and not op.startswith('j'),why)
        counts[prefix+op]+=1
    need(pos=={k:len(v) for k,v in code.items()},'incomplete instruction coverage')
    thunks=[]
    for name in code:
        for line in read('objdump','-r','-j',name,obj).splitlines():
            if THUNK in line:
                fields=line.split()
                need(len(fields)==3 and fields[1]=='R_X86_64_PLT32' and
                     re.fullmatch(THUNK+r'-0x0*4',fields[2]),'unexpected thunk relocation')
                thunks.append((name,int(fields[0],16)))
    need(seen and len(thunks)==len(seen) and set(thunks)==seen,'unmatched return-thunk relocation')
    return dict(sorted(counts.items()))

def object_record(obj,names,linked):
    exported=sorted(l.split()[-1] for l in read('nm','-g','--defined-only',obj).splitlines()
                    if l.strip() and not l.split()[-1].startswith('__pfx_'))
    need(exported==sorted(names),f'{obj.name} expected exports {names}, got {exported}')
    undefined=sorted({l.split()[-1] for l in read('nm','-u',obj).splitlines() if l.strip()})
    need(undefined==[THUNK],f'{obj.name} expected only {THUNK}, got {undefined}')
    table=read('objdump','-t',obj).splitlines()
    records=[]
    for key in names:
        # Visibility words such as .hidden are after the size, beyond the tab.
        fields=[s.partition('\t') for s in table]
        secnames=[left.split()[-1] for left,sep,right in fields
                  if sep and right.split() and right.split()[-1]==key and ' F ' in left]
        need(len(secnames)==1,'function section '+key)
        records.append(verify_obj(obj,secnames[0],key,linked))
    return dict(exports=exported,undefined=undefined,functions=records,object_sha256=h(obj))

def difference(a,b,path=''):
    if type(a)!=type(b):return path or 'record'
    if isinstance(a,dict):
        for k in sorted(set(a)|set(b)):
            field=(path+'.' if path else '')+k
            if k not in a or k not in b:return field
            changed=difference(a[k],b[k],field)
            if changed:return changed
    elif isinstance(a,list):
        if len(a)!=len(b):return path+'.length'
        for i,(x,y) in enumerate(zip(a,b)):
            changed=difference(x,y,f'{path}[{i}]')
            if changed:return changed
    elif a!=b:return path or 'record'
    return None

def one_line(exc):
    return ' '.join(str(exc).split())[:260] or type(exc).__name__

def rust_record(tool,obj,names,linked):
    info=json.loads((tool.parent/'out/objcheck-compiler.json').read_bytes(),object_pairs_hook=unique)
    need(h(tool)==info['binary_sha256'] and
         h(Path(__file__).with_name('foundry_objcheck.rs'))==info['source_sha256'] and
         h(tool.parent/'out/rustc.txt')==info['rustc_sha256'],'reader changed after compilation')
    args=[tool,obj,','.join(names)]+([image] if linked else [])
    result=sp.run(args,capture_output=True,timeout=30)
    need(result.returncode==0 and not result.stderr,
         result.stderr.decode(errors='replace').strip() or f'reader exit {result.returncode}')
    return json.loads(result.stdout,object_pairs_hook=unique)

def unique(pairs):
    need(len(pairs)==len(dict(pairs)),'duplicate JSON key')
    return dict(pairs)

def dual_check(dest,obj,names,linked,tool,expected):
    records={}
    for label,check in [('audit',lambda:object_record(obj,names,linked)),
                        ('objcheck',lambda:rust_record(tool,obj,names,linked))]:
        try:record=check()
        except Exception as exc:record=dict(refusal=one_line(exc))
        records[label]=record
        (dest/(obj.name+'.'+label+'.json')).write_text(json.dumps(record,sort_keys=True)+'\n')
    a,b=records.values()
    try:
        for label,r in records.items():
            need(type(r)==dict,label+' invalid record')
            if 'refusal' in r:raise ValueError(label+' '+str(r['refusal']))
        mismatch=difference(a,b)
        need(not mismatch,'readers differ at '+str(mismatch))
        need(a['object_sha256']==expected,'object_sha256 differs from Kbuild')
        return a['functions']
    except Exception as exc:
        # Podman discards /work when a command fails. Save both decisions in
        # the retained log too. Encode so the diagnostic filter sees no fake lines.
        receipt=dict(object=obj.name,arm=dest.name,trial=dest.parent.name,**records)
        raw=json.dumps(receipt,sort_keys=True).encode()
        print('KF_OBJECT_PAIR '+base64.b64encode(raw).decode(),file=sys.stderr,flush=True)
        raise ValueError(obj.name+' '+one_line(exc)) from exc

def compile_reader(compiler='rustc'):
    src=Path(__file__).resolve().with_name('foundry_objcheck.rs')
    source=h(src)
    output=Path('foundry_objcheck')
    need(not output.exists(),'unexpected existing reader')
    start=time.monotonic_ns()
    sp.run([compiler,'--edition=2021','-O','-Coverflow-checks=y','-Dwarnings',src,'-o',output],check=True)
    elapsed=(time.monotonic_ns()-start)//1000000
    need(h(src)==source,'reader source changed during compilation')
    info=dict(source_sha256=source,binary_sha256=h(output),rustc_sha256=h('out/rustc.txt'),compile_ms=elapsed)
    Path('out/objcheck-compiler.json').write_text(json.dumps(info,sort_keys=True)+'\n')
    print('Reader',source,Path('out/rustc.txt').read_text().splitlines()[0],elapsed,'ms',flush=True)

def main(build,output,arm,stage):
    tool=Path(build).resolve().parent/"foundry_objcheck"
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
        results=dual_check(dest,obj,names,not preflight,tool,meta['object_sha256'])
        dis=read('objdump','-drwz',obj)
        (dest/(name+'.dis')).write_text(dis)
        try:
            counts=instructions(obj,dis)
        except ValueError as exc:
            raise ValueError(obj.name+' '+str(exc)) from exc
        print('Instructions',dest.parent.name,arm,obj.name,json.dumps(counts,sort_keys=True),flush=True)
        compiled.extend(k for k in names if k!='kf_bbp')
        linked.extend(results)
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
        if sys.argv[1:]==['--compile-reader']:compile_reader()
        else:main(sys.argv[1],sys.argv[2],sys.argv[3],int(sys.argv[4]))
    except Exception as exc:
        raise SystemExit('HOLD · Rust audit · '+one_line(exc))
