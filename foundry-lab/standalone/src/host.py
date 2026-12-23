"""Host policy and deterministic experiment plans."""
from pathlib import Path
import os, re, json, hashlib, subprocess, time, fcntl, stat, shutil
HOME=Path.home()
BASE=Path(__file__).resolve().parents[1]
STORE=HOME/'.local/state/foundry-lab'
APP=HOME/'.local/share/foundry-lab'
PROJECT=HOME/'projects/kernel-foundry'
if not PROJECT.is_dir() and (HOME/"projects/Kernel-foundry/kernel-foundry/.git").is_dir():
    PROJECT=HOME/"projects/Kernel-foundry/kernel-foundry"
UNIT='foundry-lab.service'
PORT=30861
GUARD=STORE/'paused'
# A controller restart ends only these pause markers: the owner's pause, a stale marker from an older
# controller, and an Unreal pause whose editor has closed. Integrity and cleanup pauses always hold.
RESTART_CLEARS=('Paused by owner','Recovered saved state','Unreal detected')
def restart_clears(marker,engine,pending):
    """True only when no Unreal process runs and no interrupted job or container cleanup is pending."""
    return marker in RESTART_CLEARS and not engine and not pending
ACTORS=('codex','claude','owner')
ARMS=('reference','candidate','corrected')
def demand(test,reason):
    if not test:raise ValueError(reason)
def encode(o):return json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def atomic(p,data):
    import tempfile
    fd,n=tempfile.mkstemp(dir=p.parent)
    try:
        with os.fdopen(fd,'w') as f:
            f.write(data); f.flush();os.fsync(f.fileno())
        os.replace(n,p)
        parent=os.open(p.parent,os.O_DIRECTORY)
        try:os.fsync(parent)
        finally:os.close(parent)
    finally:Path(n).unlink(missing_ok=True)
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def run(*args,timeout=20):
    p=subprocess.run(args,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=timeout)
    if p.returncode:raise RuntimeError(f'{args[0]} ({p.returncode}) '+(p.stderr or p.stdout)[-950:])
    return p.stdout.strip()
def ctl(*args):return run('systemctl','--user',*args,timeout=30)
def revision():
    try:
        v=run('git','-C',str(PROJECT),'rev-parse','--verify','HEAD',timeout=3)
        if re.fullmatch('[a-f0-9]{40,64}',v):return v
    except Exception:pass
    return 'unavailable'
UE=re.compile(r'^(unrealeditor|ue[45]editor|unreallightmass|unrealpak|unrealbuildtool|shadercompilew|shadercompileworker|automationtool|unrealgame|unrealengine|unrealinsights|unrealfrontend|unrealzenserver|unrealrender|moviepipeline|unrealeditor-cmd)(?:[-._0-9a-z]*)$',re.I)
UEBIN=re.compile(r'/(?:Linux_Unreal_Engine[^/]*|UnrealEngine[^/]*)/Engine/Binaries/(?:Linux/|DotNET/)',re.I)
def unreal(proc=Path('/proc')):
    """Look at live executables and argv0, never arbitrary text in a shell command."""
    hits=[]
    for p in proc.iterdir():
        if not p.name.isdecimal():continue
        try:
            if p.stat().st_uid!=os.getuid():continue
            comm=(p/'comm').read_text(errors='replace').strip()
            try:exe=os.readlink(p/'exe')
            except OSError:exe=''
            args=(p/'cmdline').read_bytes()[:6144].decode(errors='replace').split('\0')
            if not args or not args[0]:continue
            names=[comm,Path(exe).name,Path(args[0]).name]
            if 'dotnet' in names:names.extend(Path(a).name for a in args[1:4] if a.endswith('.dll'))
            engine=UEBIN.search(exe) or UEBIN.search(args[0])
            if any(UE.fullmatch(n) for n in names) or (engine and not any(n in ('zenserver','UnrealTraceServer','EpicWebHelper') for n in names)) or any(a.lower().endswith('.uproject') for a in args[1:] if a) and ('/Binaries/Linux/' in exe):
                hits.append(f'{comm} · {p.name}')
        except (FileNotFoundError,ProcessLookupError):continue
        except PermissionError:
            if p.exists():hits.append('Unreadable process '+p.name)
    return hits[:8]
def cpulist(ids):return ','.join(map(str,ids))
def resources():
    ids=sorted(os.sched_getaffinity(0))
    cores={}
    for i in ids:
        try:key=Path(f'/sys/devices/system/cpu/cpu{i}/topology/thread_siblings_list').read_text().strip()
        except OSError:key=str(i)
        cores.setdefault(key,[]).append(i)
    quota=min(64,len(ids)//2)
    selected=[]
    for group in reversed(list(cores.values())):
        if len(selected)+len(group)<=quota:selected+=group
    if not selected:selected=ids[-quota:] if quota else []
    mem={s.split(':')[0]:int(s.split()[1])//1024 for s in Path('/proc/meminfo').read_text().splitlines() if s.startswith(('MemTotal:','MemAvailable:'))}
    total=mem['MemTotal'];budget=total//2
    kvm=Path('/dev/kvm')
    accel=False
    if kvm.exists():
        try:
            with kvm.open('r+b',buffering=0) as h:accel=fcntl.ioctl(h,0xae00,0)==12
        except OSError:pass
    nested='unknown'
    for mod in ('kvm_amd','kvm_intel'):
        p=Path('/sys/module')/mod/'parameters/nested'
        if p.exists():
            try:nested='enabled' if p.read_text().strip().lower() in ('1','y','yes') else 'disabled'
            except OSError:pass
    return dict(cpus=len(selected),ids=sorted(selected),hostcpus=len(ids),ram=budget,hostram=total,available=mem['MemAvailable'],kvm=accel,nested=nested)
def plan(kind,mode,target,res):
    demand(target in ('candidate','corrected'),'Unknown Rust target')
    demand(mode in ('auto','kvm','nested','both','tcg'),'Unknown execution layer')
    demand(kind in ('smoke','stress','soak','compare','timing'),'Unknown test')
    demand(res['cpus']>=1 and res['ram']>=1024,'Insufficient half-host budget')
    if mode=='auto':mode='kvm' if res['kvm'] else 'tcg'
    demand(mode=='tcg' or res['kvm'],'KVM was requested but /dev/kvm is unavailable to this user')
    if mode in ('both','nested'):demand(res['nested']!='disabled','Nested KVM is off on this host. Direct mode is available.')
    if kind=='timing':demand(mode=='kvm','Timing is restricted to direct KVM')
    layers=['kvm','nested'] if mode=='both' else [mode]
    cores=min(res['cpus'],2 if mode=='tcg' else 64)
    # All compared guests use the same RAM, CPUs and rounds. Keep the rest unused.
    heavy=kind in ('stress','soak')
    cap=min(res['ram']-(2048 if 'nested' in layers else 768),res['available']-max(2048,res['hostram']//4))
    mib=min(1024 if mode=='tcg' else (16384 if heavy else 1024),cap//128*128)
    demand(mib>=384 and mib>=256+16*cores,'Insufficient available RAM right now')
    mb=min(1024,(mib//2)//cores) if heavy else min(12,(mib//4)//cores)
    rounds={'soak':16,'stress':8,'smoke':1,'compare':2,'timing':1}[kind]
    seq={'compare':['reference',target],'timing':['reference',target,'reference']*5,
         'soak':[target]*8,'stress':[target],'smoke':[target]}[kind]
    return [dict(arm=a,layer=k,cores=cores,rounds=rounds,mib=mib,mb=mb) for a in seq for k in layers]
def admission(res,slot):
    hits=unreal()
    demand(not hits,'Unreal active • '+', '.join(hits))
    demand(res['cpus']>=slot['cores'],'Host affinity changed')
    overhead=1536 if slot['layer']=='nested' else 384
    demand(res['available']>=slot['mib']+overhead+max(1024,res['hostram']//5),'Waiting for desktop memory headroom')
    demand(res['ram']>=slot['mib']+overhead,'Host budget changed')
    demand(slot['layer'] not in ('kvm','nested') or res['kvm'],'KVM no longer available')
    demand(shutil.disk_usage(STORE).free>1024**3,'Less than 1 GiB of free space')
def podman_args(image,slot,res,tag):
    cpu=res['cpus'];mem=res['ram']
    args=['podman','--remote=false','run','-i','--rm','--pull=never','--name','kf-'+tag,'--network=none','--http-proxy=false',
          '--cap-drop=ALL','--security-opt=no-new-privileges','--read-only','--read-only-tmpfs=false','--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=64m,mode=1777',
          '--pids-limit=128',f'--cpus={cpu}',f'--cpuset-cpus={cpulist(res["ids"][:cpu])}',f'--memory={mem}m',f'--memory-swap={mem}m',
          '--ulimit=core=0:0','--ulimit=nofile=256:256','--log-driver=none','--user=0:0']
    if slot['layer'] in ('kvm','nested'):args+=['--device=/dev/kvm','--group-add=keep-groups']
    return args+[image,'/lab/start',str(cpu),str(mem),slot['layer'],slot['arm'],tag,str(slot['cores']),str(slot['mib']),str(slot['rounds']),str(slot['mb'])]
