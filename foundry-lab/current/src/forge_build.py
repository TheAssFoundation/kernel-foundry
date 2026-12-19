"""Controller side of the Foundry diagnostic builder. Never execute model text here."""
from host import STORE,BASE,HOME,PROJECT,GUARD,demand,atomic,sha,cpulist,admission,resources,unreal,encode
from pathlib import Path
import hashlib,json,os,re,shutil,stat,subprocess,tarfile,time,tempfile,traceback,signal
import runner
import receipt_types as types
from journal import stamp
PILOT=BASE/'src/cycle_pilot'
WORK=STORE/'cycle'
ARCHIVE='linux-7.3.8.tar.xz'
PIN='92e118f37ec9971bb20f91144cc5907fac4af7899f60109681ce2462e0e22eec'
ARMS=('reference','candidate','corrected')
HELPERS=['int_pow','int_sqrt','num_digits','crc16','crc7_be']
HEX=r'[a-f0-9]{64}'
def hashval(data):
    return hashlib.sha256(encode(data).encode()).hexdigest()
def checked(path,limit=268435456):
    demand(path.resolve()==path and path.is_file() and path.stat().st_nlink==1 and path.stat().st_size<=limit,'Missing or redirected file '+path.name)
    return path
def read(path):
    return json.loads(checked(path,4000000).read_bytes())
def inputs():
    opts=[WORK/'inputs',PROJECT,PROJECT/'downloads',PROJECT/'lab',PROJECT/'sources',PROJECT/'vendor',PROJECT/'cache',PROJECT/'upstream',PROJECT/'out',PROJECT/'out/downloads',PROJECT/'out/cache',PROJECT/'out/sources',PROJECT/'distfiles',PROJECT/'evidence/7.3.8',PROJECT/'lab/downloads',PROJECT/'lab/cache',HOME/'.cache/kernel-foundry/downloads',HOME/'Downloads',HOME/'Documents',HOME/'projects',HOME/'.cache/kernel-foundry',HOME/'.local/share/kernel-foundry']
    return next((d/ARCHIVE for d in opts if (d/ARCHIVE).is_file() and (d/ARCHIVE).resolve()==d/ARCHIVE),None)
def toolchain():
    # Arch package or a single native rustup toolchain. Never expose .cargo or the rustup home.
    src=Path('lib/rustlib/src/rust/library/core/src/lib.rs')
    if (Path('/usr')/src).is_file() and Path('/usr/bin/rustc').is_file() and not Path('/usr/bin/rustc').resolve().name=='rustup':
        return Path('/usr')
    for d in sorted((HOME/'.rustup/toolchains').glob('*x86_64-unknown-linux-gnu'),key=lambda p:(not p.name.startswith('stable'),p.name)):
        if (d/src).is_file() and (d/'bin/rustc').is_file() and d.resolve()==d:return d
    return None
def readiness():
    missing=[]
    if not inputs():missing.append(ARCHIVE)
    if not toolchain():missing.append('Rust with matching rust-src')
    if not any(p.is_file() for p in [Path('/usr/bin/bindgen'),HOME/'.cargo/bin/bindgen',HOME/'.local/bin/bindgen']):missing.append('bindgen')
    missing.extend(t for t in ('podman','gcc','make','clang','bison','flex','bc','objdump','openssl','perl','python3','tar','xz','ld','nm','objcopy','readelf','ar') if not Path('/usr/bin',t).exists())
    return missing
def pilot_hashes(root):
    return {p.relative_to(root).as_posix():sha(checked(p)) for p in sorted(root.rglob('*')) if p.is_file() and '__pycache__' not in p.parts}
def version():
    hashes=pilot_hashes(PILOT)
    demand(hashes==read(BASE/'src/cycle-files.json'),'Builder sources have changed. Verify installation.')
    return hashval(hashes)
def cmdpath(p):
    demand(p.resolve()==p and ':' not in str(p) and ',' not in str(p),'Unusable mount location')
    return str(p)
class Unavailable(RuntimeError):
    """No compiler was admitted. A subsequent owner Start may recheck capacity."""

def budget(caps):
    mem=min(caps['ram'],caps['available']-max(2048,caps['hostram']//4),24576)
    jobs=min(8,caps['cpus'],mem//1800)
    if mem<8192 or jobs<1:raise Unavailable('Need at least 8 GiB free inside the half-host limit')
    return mem,jobs

def preflight():
    try:
        missing=readiness()
        demand(not missing,'Build needs '+', '.join(missing))
        cap=resources()
        admission(cap,dict(cores=1,layer='tcg',mib=1024))
        # The transfer and extracted copy can coexist (384 MiB each).
        # Leave headroom for the 32 MiB build log, turn data and filesystem metadata.
        demand(shutil.disk_usage(STORE).free>=3*1024**3,'Need 3 GiB free to build and retain a 2 GiB reserve')
        budget(cap)
        return cap
    except (OSError,ValueError,RuntimeError) as exc:
        raise Unavailable(str(exc)) from exc

# Run in the same networkless mount namespace, with the exact PATH used by the
# builder. The binary stdout channel must remain empty until native.sh exports.
# On failure the container and its tmpfs disappear, but stderr survives.
VERSION_PROBE = r"""
import hashlib,json,os,re,subprocess,sys
versions={}
for tool,arg in (('rustc','-vV'),('gcc','--version'),('bindgen','--version')):
    try:
        data=subprocess.check_output([tool,arg],stderr=subprocess.DEVNULL,timeout=8)
        line=data[:1024].partition(b'\n')[0].decode('utf-8','replace')
        match=re.search(r'(?<![0-9.])\d+\.\d+(?:\.\d+){0,2}(?![0-9.])',line)
        if match and line.startswith(tool+' '):
            versions[tool]=[match[0],hashlib.sha256(data).hexdigest()]
    except (OSError,subprocess.SubprocessError):
        pass
print('KF_TOOLCHAIN '+json.dumps(versions,sort_keys=True,separators=(',',':')),file=sys.stderr,flush=True)
os.execv('/bin/bash',['/bin/bash','/pilot/native.sh',*sys.argv[1:]])
"""

def command(folder,recipe,stage,tag,caps,source,tc):
    root=folder/'empty-root'
    root.mkdir()
    for name in ('bin','sbin','lib','lib64'):
        (root/name).symlink_to('usr/bin' if 'bin' in name else 'usr/lib')
    for name in ('etc','run','tmp','dev','sys','proc','usr','work','pilot','inputs','tc','tools'):
        (root/name).mkdir()
    for sub in ('bin','lib','include','share'):(root/'usr'/sub).mkdir()
    (root/'inputs/linux.tar.xz').touch()
    if not Path('/usr/bin/bindgen').is_file():(root/'tools/bindgen').touch()
    (root/'etc/passwd').write_text('root:x:0:0::/work:/bin/false\n')
    (root/'etc/group').write_text('root:x:0:\n')
    mem,jobs=budget(caps)
    args=['podman','--remote=false','run','--rm','--name','kf-'+tag,'--network=none','--http-proxy=false',
          '--cap-drop=ALL','--security-opt=no-new-privileges','--read-only','--read-only-tmpfs=false',
          '--tmpfs=/work:rw,exec,nosuid,nodev,size='+str(mem*2//3)+'m,mode=700',
          '--tmpfs=/tmp:rw,exec,nosuid,nodev,size=128m,mode=1777','--user=0:0','--pids-limit=640',
          '--cpus='+str(jobs),'--cpuset-cpus='+cpulist(caps['ids'][:jobs]),'--memory='+str(mem)+'m','--memory-swap='+str(mem)+'m',
          '--ulimit=core=0:0','--log-driver=none','--workdir=/work','--env=PATH=/tools:/tc/bin:/usr/bin:/bin',
          '--env=PYTHONDONTWRITEBYTECODE=1','--env=LC_ALL=C']
    def mount(p,dest,flags='ro,nosuid,nodev'):
        args.extend(['-v',cmdpath(p)+':'+dest+':'+flags])
    for sub in ('bin','lib','include','share'):
        mount(Path('/usr',sub),'/usr/'+sub)
    if tc!=Path('/usr'):mount(tc,'/tc')
    if not Path('/usr/bin/bindgen').is_file():
        bindgen=next(p for p in (HOME/'.cargo/bin/bindgen',HOME/'.local/bin/bindgen') if p.is_file())
        mount(bindgen,'/tools/bindgen')
    mount(recipe,'/pilot','ro,nosuid,nodev,noexec')
    mount(source,'/inputs/linux.tar.xz','ro,nosuid,nodev,noexec')
    return args+['--rootfs',cmdpath(root),'/usr/bin/python3','-I','-B','-c',VERSION_PROBE,str(stage),str(jobs),str(mem)]
def unpack(path,out):
    out.mkdir()
    total=0
    with tarfile.open(path,'r:') as tar:
        for i,member in enumerate(tar):
            total+=member.size
            demand(total<384*1024**2 and i<300 and member.size>=0,'Artifact limits exceeded')
            parts=Path(member.name).parts
            demand(not member.name.startswith('/') and len(parts)<=4 and all(re.fullmatch('[a-zA-Z0-9._-]{1,100}',x) and x not in ('.','..') for x in parts),'Invalid artifact name')
            if member.isdir():continue
            demand(member.isreg() and not member.issparse() and parts,'Unexpected artifact type')
            dest=out.joinpath(*parts)
            dest.parent.mkdir(exist_ok=True,parents=True)
            with dest.open('xb') as w,tar.extractfile(member) as f:
                shutil.copyfileobj(f,w)
            demand(dest.stat().st_size==member.size,'Truncated artifact')
            dest.chmod(0o400)
def evidence(path,schema):
    return types.read(checked(path,4000000),schema)

def object_pair(folder,obj,records,linked,proofs):
    rec=evidence(folder/(obj+'.kbuild.json'),types.KBUILD)
    scope='/'.join((folder.parent.name,folder.name,obj))
    names={'foundry_math.o':HELPERS[:3], 'foundry_bbp.o':['kf_bbp'],
           'foundry_crc16.o':['crc16'],'foundry_crc7_be.o':['crc7_be']}[obj]
    funcs=[f for f in records if f['name'] in names]
    demand([x['name'] for x in funcs]==names,'Wrong function scope '+scope)
    for f in funcs:
        used=set()
        thunk=False
        for i,kind,label in f['relocations']:
            field=set(range(i,i+4))
            demand(i<=f['size']-4 and not used.intersection(field),scope+' relocation bounds')
            used.update(field)
            if kind=='R_X86_64_PLT32' and re.fullmatch(r'__x86_return_thunk-0x0*4',label):
                thunk=True
            else:
                demand(kind=='R_X86_64_32S' and label.startswith('.rodata'),scope+' relocation target')
        demand(thunk,scope+' missing return thunk')
    expected=dict(functions=funcs,object_sha256=rec['object_sha256'],exports=sorted(names),
                  undefined=['__x86_return_thunk'])
    for suffix in ('.audit.json','.objcheck.json'):
        path=folder/(obj+suffix)
        types.agree(evidence(path,types.pair(linked)),expected,path.name)
    demand(sha(checked(folder/obj))==rec['object_sha256'] and
           sha(checked(folder/('.'+obj+'.cmd')))==rec['cmd_sha256'] and
           [x for x in rec['argv'] if 'overflow-checks' in x.replace('_','-')]==['-Coverflow-checks=y'],
           'Invalid Kbuild receipt '+scope)
    for fn in (obj+'.kbuild.json',obj+'.audit.json',obj+'.objcheck.json',obj[:-2]+'.reloc',obj[:-2]+'.dis'):
        path=checked(folder/fn,4000000)
        demand(path.stat().st_size,'Empty build receipt '+fn)
        proofs[scope+":"+fn]=sha(path)
    return rec

def verify_prelink(out,ref,stage,receipts):
    """Bind both prelink checks to the actual Kbuild objects and retained diagnostics."""
    proofs={}
    for trial in ('1','2'):
        for arm in ('candidate','corrected'):
            d=out/trial/('check-'+arm)
            meta=evidence(d/'objects.json',types.PRELINK)
            names=['int_pow','int_sqrt','num_digits']
            objects=['foundry_math']
            if arm=='candidate':
                names=['kf_bbp']+names+HELPERS[3:]
                objects+=['foundry_bbp','foundry_crc16','foundry_crc7_be']
            demand(meta['arm']=='check-'+arm and meta['config']==ref['config'] and meta['flags']==ref['flags']
                   and [v['name'] for v in meta['objects']]==names,'Prelink scope or flags changed')
            for name in objects:
                obj=name+'.o'
                rec=object_pair(d,obj,meta['objects'],False,receipts)
                demand(rec['config_sha256']==ref['config'] and rec['KBUILD_RUSTFLAGS']==ref['flags'],
                       'Prelink configuration changed')
                if name in ('foundry_math','foundry_bbp') or name.removeprefix('foundry_') in HELPERS[:stage]:
                    demand(sha(checked(out/trial/arm/obj))==rec['object_sha256'],'Prelink and linked input differ '+obj)
            proofs[trial+'/'+arm]=[sha(checked(d/name)) for name in ('objects.json','kbuild.log.gz')]
    return hashval(proofs)

def verify_build(out,stage):
    manifest=evidence(out/'manifest.json',types.MANIFEST)
    compiler=evidence(out/'objcheck-compiler.json',types.COMPILER)
    demand(compiler['source_sha256']==sha(checked(PILOT/'foundry_objcheck.rs')) and
           compiler['rustc_sha256']==sha(checked(out/'rustc.txt',65536)), 'Reader compiler or source changed')
    receipts={'compiler':sha(out/'objcheck-compiler.json')}
    demand(manifest['trials']==2 and manifest['stage']==stage and stage in (3,4,5) and manifest['promotion']=='HOLD','Invalid build result')
    control=checked(out/'control.log').read_text().splitlines()
    demand(control==[f'PASS width={i} math=65536 crc16_single=16777216 crc7_single=65536 buffers=65536' for i in (2,11)],'Control test receipt missing')
    images={}
    cfg=checked(out/'new.config')
    demand({'CONFIG_RUST=y','CONFIG_CRC16=y','CONFIG_CRC7=y','CONFIG_RUST_OVERFLOW_CHECKS=y','CONFIG_MITIGATION_RETHUNK=y','CONFIG_MITIGATION_RETPOLINE=y'}<=set(cfg.read_text().splitlines()),'Configuration mismatch')
    ref=manifest['arms']['reference']
    demand([x for x in ref['flags'] if 'overflow-checks' in x.replace('_','-')]==['-Coverflow-checks=y'],
           'Invalid overflow-check flags in build evidence')
    for arm in ARMS:
        doc=manifest['arms'][arm]
        a,b=[out/n/arm for n in ('1','2')]
        for d in (a,b):
            types.agree(evidence(d/'linked.json',types.ARM),doc,arm+'/linked.json')
            receipts[d.parent.name+'/'+arm+'/linked.json']=sha(d/'linked.json')
        demand(doc['arm']==arm,'Wrong linked arm')
        demand(doc['flags']==ref['flags'] and doc['flags'] and doc['probe']==ref['probe'] and doc['config']==sha(cfg),'Build pair mismatch')
        demand(doc['image']==sha(checked(a/'image.bzImage')) and doc['vmlinux']==sha(checked(a/'vmlinux')),'Image drift')
        names=HELPERS[:stage] if arm!='reference' else []
        demand(doc['compiled']==names and sorted(i['name'] for i in doc['rust'])==sorted(names+['kf_bbp']),'Helper set mismatch')
        for item in doc['rust']:
            demand(item['size']>0 and re.fullmatch(HEX,item['linked_sha256']) and item['relocations'],'Missing linked proof')
        for name in ['foundry_bbp']+(['foundry_math'] if names else [])+['foundry_'+k for k in names[3:]]:
            for d in (a,b):
                obj=name+'.o'
                receipt=object_pair(d,obj,doc['rust'],True,receipts)
                demand(receipt['object_sha256']==sha(a/obj) and receipt['config_sha256']==sha(cfg)
                       and receipt['KBUILD_RUSTFLAGS']==ref['flags'],'Invalid Kbuild receipt')
        images[arm]=doc['image']
    demand(len(set(images.values()))==3,'Some arms are identical')
    c=manifest['arms']['corrected']
    demand(c['members']==sum(c['archives'].values())==len(read(out/'1/corrected/members.json')),'Invalid census')
    prelink=verify_prelink(out,ref,stage,receipts)
    return dict(stage=stage,prelink=prelink,objcheck=hashval(receipts),reader=compiler,config=ref['config'],probe=ref['probe'],images=images,members=c['members'],archives=c['archives'],
                compiled=c['compiled'],linked=[e['name'] for e in c['rust'] if e['name']!='kf_bbp'],
                code={k:hashval([[e['name'],e['original_sha256']] for e in manifest['arms'][k]['rust']]) for k in ARMS},
                flags=hashval(ref['flags']),tests=control,trials=2,manifest=sha(out/'manifest.json'))
def check_output_sizes(log,tar):
    demand(log.stat().st_size<32*1024**2 and tar.stat().st_size<384*1024**2,'Build output exceeds budget')

def execute(relay,folder,stage,head):
    cap=preflight()  # repeat immediately before admission, after the model call
    src=inputs()
    tag=os.urandom(12).hex()
    cmd=command(folder,folder/'pilot',stage,tag,cap,src,toolchain())
    return run_build(relay,folder,stage,head,cmd,tag)

def run_build(relay,folder,stage,head,cmd,tag):
    """Share supervision and verification with the offline release check."""
    atomic(folder/'build-command.json',encode(dict(argv=cmd,at=stamp(),source=PIN,version=version())))
    marker=STORE/'logs'/(tag+'.live')
    tar=folder/'result.tar'
    log=folder/'build.log'
    proc=None
    try:
        with relay.lock:
            relay.guard(head)
            demand(not unreal(),'Unreal started before implementation')
            atomic(marker,folder.name)
            relay.lab.pending.add(tag)
            with tar.open('xb') as stdout,log.open('xb') as stderr:
                try:
                    proc=subprocess.Popen(cmd,stdout=stdout,stderr=stderr,stdin=subprocess.DEVNULL,start_new_session=True)
                except OSError as exc:
                    raise Unavailable('Could not start Podman: '+str(exc)) from exc
        start=time.monotonic()
        last=''
        while proc.poll() is None:
            relay.cancel.wait(.35)
            relay.guard(head)
            if shutil.disk_usage(STORE).free<2*1024**3:raise Unavailable('Build stopped to reserve 2 GiB')
            demand(time.monotonic()-start<7200,'Two-hour build deadline')
            check_output_sizes(log,tar)
            with log.open('rb') as f:
                f.seek(max(0,log.stat().st_size-4096))
                lines=f.read().decode(errors='replace').splitlines()
            status=next((x for x in reversed(lines) if x.startswith(('Trial ','Running C ','Unpacking ','Native images ','Checking isolated'))),None)
            if status and status!=last:
                relay.save(message=status[:150])
                last=status
        relay.guard(head)
        # The final write can land between the last poll and process exit.
        check_output_sizes(log,tar)
        text=log.read_text(errors='replace')
        if proc.returncode in (125,126,127) and 'Checking isolated build limits' not in text:
            raise Unavailable('Container did not start (Podman '+str(proc.returncode)+')')
        from cycle_pilot.build_log import diagnose
        issue=diagnose(proc.returncode,text)
        if issue:raise ValueError(issue)
        if shutil.disk_usage(STORE).free<2*1024**3+tar.stat().st_size+16*1024**2:
            raise Unavailable('Need free space for extraction and a 2 GiB reserve')
        unpack(tar,folder/'out')
        result=verify_build(folder/'out',stage)
        result.update(log=sha(log),source=PIN,recipe=version())
        return result
    finally:
        if proc:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=2)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=3)
            try:runner.halt(tag)
            except Exception:
                relay.lab.pause('Check build container cleanup')
                raise
        marker.unlink(missing_ok=True)
        relay.lab.pending.discard(tag)
        tar.unlink(missing_ok=True)

