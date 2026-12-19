"""In-place, reversible Foundry Lab dashboard update. Python 3.11+, local user only."""
import argparse, re, os, sys, json, fcntl, hashlib, stat, subprocess, urllib.request, time, shutil, tempfile, zipfile
from pathlib import Path
from contextlib import contextmanager
HOME=Path.home()
APP=HOME/'.local/share/foundry-lab'
STORE=HOME/'.local/state/foundry-lab'
TURNS=STORE/'turns'
UNIT='foundry-lab.service'
MCP='foundry-mcp.service'
URL='http://127.0.0.1:30861'
CORE='src/controller.py'
UI='assets/index.html'
EXTRA=('src/turn_packet.py','src/turn_worker.py','src/turns.py')
CONFIG=TURNS/'clients.json'

def need(v,s):
    if not v:raise ValueError(s)
def sha(data):return hashlib.sha256(data).hexdigest()
def raw(p):
    need(p.resolve()==p and p.is_file() and p.stat().st_nlink==1 and p.stat().st_uid==os.getuid(),'Missing or redirected '+str(p))
    return p.read_bytes()
def syncdir(path):
    fd=os.open(path,os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
def put(p,expected,body,private=False):
    need(p.parent.resolve()==p.parent,'Redirected directory '+str(p.parent))
    if expected is None:
        need(not os.path.lexists(p),'Refusing to overwrite '+str(p))
        mode=0o600
    else:
        need(raw(p)==expected,'Changed during setup. Preserved '+str(p))
        mode=stat.S_IMODE(p.stat().st_mode)&0o755
    if body is None:p.unlink()
    else:
        with tempfile.NamedTemporaryFile(dir=p.parent,delete=False,mode='wb') as f:
            f.write(body);f.flush();os.fsync(f.fileno())
        tmp=Path(f.name)
        if private:mode=0o600
        try:
            tmp.chmod(mode)
            if expected is None:os.link(tmp,p)
            else:os.replace(tmp,p)
        finally:tmp.unlink(missing_ok=True)
    syncdir(p.parent)

def ctl(*args):
    p=subprocess.run(['/usr/bin/systemctl','--user',*args],capture_output=True,text=True,timeout=65)
    need(p.returncode==0,'User service command failed · '+' '.join(args)+' · '+p.stderr[:220])
def dashboard():
    key=raw(STORE/'ticket').decode().strip()
    req=urllib.request.Request(URL+'/state',headers={'X-Lab-Key':key})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=3) as r:
        return json.load(r)
def settled_queue(s):
    # A recorded failed check has no live process. Preserve it for the new worker.
    queue=s['queue']
    return not queue or (queue[0]['state']=='blocked' and all(
        j['state'] in ('blocked','queued') for j in queue))

def read_status():
    need(not (APP/'standby').exists(),'Enable Foundry Lab and install Foundry Exchange first.')
    s=dashboard()
    need(not s.get('relay',{}).get('active'),'Use Stop after this turn before changing the installation.')
    need(settled_queue(s) and not s['worker'],'A guest job is open. Leave it undisturbed until it finishes.')
    need(s['phase'] in ('open','paused') and not s['error'],'Wait for the controller to settle.')
    need(s['phase']=='paused' or (s['mcp'] and not s['engine'] and not s['guard']),'MCP or the Unreal guard needs attention.')
    return s
@contextmanager
def lock(name):
    path=STORE/name
    fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('A lab call or update is active. Let it finish first.') from None
        yield
    finally:os.close(fd)


KFT=STORE/'KernelFoundryTesting'
GUARD=STORE/'paused'
BASE_PIN='0cc09de0cf22591c3452f63832e3351d57bffd44cd9ec21c719451a9ff143b7c'
def ledger():
    base=raw(KFT/'baseline.json')
    need(sha(base)==BASE_PIN,'Unknown testing seed. Kept existing files.')
    pins=json.loads(base)
    for f in ('plan.json','tools/track.py','tools/check.py','tools/mirror.py'):
        need(sha(raw(KFT/f))==pins[f],'The installed testing tool differs · '+f)
    heads=[KFT/k for k in ('ledger.head','ledger.jsonl')]
    a=[sha(raw(p)) for p in heads]
    v=subprocess.run(['/usr/bin/python3','-E','-s','-B',str(KFT/'tools/track.py'),'verify'],cwd=KFT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=120)
    need(v.returncode==0 and 'promotion held' in v.stdout.lower(),'Ledger verification failed. '+v.stdout[-340:])
    need([sha(raw(p)) for p in heads]==a,'Ledger changed during verification')
    return a
def load(path):
    with zipfile.ZipFile(path) as z:
        need(z.testzip() is None,'ZIP integrity failed')
        manifest=json.loads(z.read('manifest.json'))
        blobs={}
        for v in manifest.values():
            for part in ('same','base','new'):
                for name,h in v[part].items():
                    need(name.startswith(('src/','assets/','proof/')) and '..' not in Path(name).parts,'Invalid file path')
                    if part=='same':continue
                    if h not in blobs:
                        data=z.read('files/'+h)
                        need(sha(data)==h,'Damaged archive · '+name)
                        if name.endswith('.py'):compile(data,name,'exec')
                        blobs[h]=data
    return manifest,blobs
def variants(files):
    manifest,blobs=files
    seen={}
    def fingerprint(name):
        if name not in seen:
            p=APP/name
            seen[name]=sha(raw(p)) if os.path.lexists(p) else None
        return seen[name]
    closest=None
    for version,v in manifest.items():
        names=sorted(set(v['base'])|set(v['new']))
        for active in (False,True):
            expected=v['new' if active else 'base']|v['same']
            diff=[k for k in [*names,*v['same']] if fingerprint(k)!=expected.get(k)]
            if not diff:
                def data(kind):return {n:blobs.get(v[kind].get(n)) for n in names}
                return version,active,data('base'),data('new')
            if closest is None or len(diff)<len(closest):closest=diff
    raise ValueError('Unknown or customized Foundry Turns files. No overwrite. Check '+', '.join(closest[:5]))
def frozen(s):
    need('relay' in s and s['phase']=='paused' and s['guard'] and not s['mcp'] and not s.get('standby')
         and not s['relay']['active'] and not s['worker'] and settled_queue(s) and not s['error'] and raw(GUARD).strip()
         and not any((STORE/'logs').glob('*.live')),'Choose Pause & save. Wait for an idle lab or a saved failed check.')
    need(s['coverage']['promotion']=='HOLD','Unexpected promotion state')
def previous(version):
    if '-cycle16' in version:return '1.6'
    if '-cycle15' in version:return '1.5'
    if '-cycle14' in version:return '1.4'
    if '-cycle133' in version:return '1.3.3'
    if '-cycle132' in version:return '1.3.2'
    if '-cycle131' in version:return '1.3.1'
    if '-cycle13' in version:return '1.3'
    if '-cycle12' in version:return '1.2'
    if '-cycle11' in version:return '1.1'
    return '1' if version.endswith('-cycle1') else None

def running(s,enabled,prior=False):
    obj=s.get('relay',{}).get('cycle')
    expected={'1.1':'1.1','1.2':'1.2','1.3':'1.3','1.3.1':'1.3','1.3.2':'1.3','1.3.3':'1.3.3','1.4':'1.4','1.5':'1.5','1.6':'1.6'}.get(prior)
    if enabled:expected='1.7'
    good=bool(obj and obj.get('version')=='foundry-cycle-1' and obj.get('release')==expected and not obj.get('error'))
    need('relay' in s and (good if enabled or prior else obj is None),'Dashboard version or build receipt mismatch.')
def bring_up(enabled,prior=False):
    ctl('start',UNIT)
    end=time.monotonic()+42
    last=''
    while time.monotonic()<end:
        try:
            s=dashboard()
            if s.get('phase')=='attention':raise RuntimeError(s['error'])
            frozen(s)
            running(s,enabled,prior)
            return s
        except (OSError,ValueError,KeyError) as e:last=str(e)
        time.sleep(.25)
    raise RuntimeError('Controller startup failed. '+last)
def previous_native_stop():
    """Read only a receipt-bound failure. Never print arbitrary private log content."""
    try:
        latest=None
        with (KFT/'ledger.jsonl').open('rb') as rows:
            for line in rows:
                if line.strip():latest=json.loads(line)
        if not latest or latest.get('state')!='BLOCKED':return
        row=latest
        actor=row['actor'].lower()
        artifact=row['artifacts'][0]
        h=artifact['sha256']
        need(actor in ('codex','claude') and re.fullmatch('[a-f0-9]{64}',h)
             and artifact['path']=='vault/'+h
             and artifact['source']==f'inbox/shared/{actor}/{h}/receipt.txt','unrecognized receipt')
        stored=raw(KFT/'vault'/h)
        need(sha(stored)==h,'receipt hash')
        doc=json.loads(stored)
        if doc.get('format')!='foundry-cycle-1':return
        c=doc['cycle']
        if c.get('action')!='native' or not c.get('log'):return
        tag=doc['run']['id']
        need(doc['actor']==actor and doc['input_ledger']==row['prev'] and tag==c['run']
             and re.fullmatch(actor+'-[a-f0-9]{10}-[a-f0-9]{10}',tag)
             and tag.startswith(actor+'-'+row['prev'][:10]+'-'),'wrong log')
        path=TURNS/'runs'/tag/'build.log'
        need(path.stat().st_size<=33*1024**2,'size')
        log=raw(path)
        need(sha(log)==c['log'],'log hash')
        lines=log.decode(errors='replace').splitlines()
        trial=next((s for s in reversed(lines) if s.startswith('Trial ')),'')
        stop=next((s for s in reversed(lines) if s.strip()),'')
        count=sum(s.startswith('warning: unreachable `pub` item') for s in lines)
        match=(trial=='Trial 1 • Kbuild candidate' and count==3 and
               stop=='ValueError: unsupported instruction foundry_math')
        print(f"Verified local native log · ledger #{int(row['seq'])} ·",
              'candidate stopped on a foundry_math instruction after three visibility warnings'
              if match else 'different failure signature. Inspect the preserved build.log.')
    except (OSError,ValueError,TypeError,IndexError,KeyError,AttributeError):
        print('Prior native log unavailable or unverified. No local diagnosis claimed.')


def change(files,wanted):
    with lock('turns-install.lock'):
        version,active,base,new=variants(files)
        initial=ledger()
        s=read_status()
        running(s,active,previous(version))
        if active==wanted:
            print('Already at the requested release. No restart.')
            return False
        frozen(s)
        if wanted and previous(version)=='1.2':previous_native_stop()
        prev,goal=(base,new) if wanted else (new,base)
        history=[]
        service_stopped=False
        try:
            with lock('gate'):
                frozen(read_status())
                marker=raw(GUARD)
                print('Updating the paused user controller · '+version,flush=True)
                ctl('stop',UNIT)
                service_stopped=True
                need(raw(GUARD)==marker and ledger()==initial,'State changed during shutdown')
                for n in sorted(goal,key=lambda k:(k==CORE,k)):
                    if prev[n]==goal[n]:continue
                    p=APP/n
                    need(p.parent.resolve()==p.parent,'Unexpected destination')
                    p.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
                    put(p,prev[n],goal[n])
                    history.append(n)
                need(variants(files)[:2]==(version,wanted),'Readback mismatch')
            need(raw(GUARD)==marker,'Pause changed')
            s=bring_up(wanted,previous(version))
            need(ledger()==initial,'Ledger changed during update')
        except BaseException as exc:
            if service_stopped:
                ctl('stop',UNIT)
                with lock('gate'):
                    for n in reversed(history):put(APP/n,goal[n],prev[n])
                    need(variants(files)[:2]==(version,active),'Rollback verification failed')
                    if not GUARD.exists():put(GUARD,None,marker)
                bring_up(active,previous(version))
                raise RuntimeError('Previous release restored. '+str(exc)) from exc
            raise
        print('Cycle 1.7 installed.' if wanted else 'Previous version restored. Saved builds and research kept.')
        print('Still paused · MCP offline · no jobs started · ledger unchanged · HOLD')
        return True
def setup_rules():
    """Opt in from the owner-side installer only. Leave the private vault guide alone."""
    folder=KFT/'inbox/shared'
    need(folder.resolve()==folder,'Redirected inbox')
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    shipped=raw(APP/'src/AGENTS.md')
    path=folder/'AGENTS.md'
    prior=None
    if os.path.lexists(path):
        need(path.lstat().st_size<=8192,'Shared AGENTS.md is too large. Preserved.')
        prior=raw(path)
        prior.decode('utf-8')
    lines=(prior or b'').splitlines()
    missing=[x for x in shipped.splitlines() if x.startswith(b'- ') and x not in lines]
    data=shipped if not prior else ((b'\n'.join(missing)+b'\n\n') if missing else b'')+prior
    need(len(data)<=8192,'Combined AGENTS.md exceeds 8192 bytes. Original preserved.')
    if data!=prior or stat.S_IMODE(path.stat().st_mode)!=0o600:
        if prior is not None:
            saved=STORE/'cycle'/('previous-rules-'+sha(prior)+'.md')
            if not os.path.lexists(saved):put(saved,None,prior)
            need(raw(saved)==prior,'Cannot verify the prior rules backup')
        put(path,prior,data,private=True)
    need(raw(path)==data and stat.S_IMODE(path.stat().st_mode)==0o600,'Rules readback failed')
    print('Private AGENTS.md verified ·',sha(data)[:12])


def setup_research():
    marker=STORE/'cycle/research-every-turn'
    if not os.path.lexists(marker):put(marker,None,b'enabled\n')
    need(raw(marker)==b'enabled\n','Unknown research setting. Preserved.')
    print('Enabled eligible RESEARCH.md on every turn')


def owner_action(op):
    need(op in ('pause','resume'),'Invalid maintenance operation')
    key=raw(STORE/'ticket').decode().strip()
    req=urllib.request.Request(URL+'/control',headers={'X-Lab-Key':key,'Content-Type':'application/json'},
                               data=json.dumps(dict(op=op,args={})).encode())
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=8) as r:
        json.load(r)
    end=time.monotonic()+85
    while time.monotonic()<end:
        s=dashboard()
        need(s['phase']!='attention' and not s['error'],s['error'] or 'Controller needs attention')
        if op=='pause' and s['phase']=='paused' and not s['mcp']:return s
        if op=='resume' and s['phase']=='open' and s['mcp']:return s
        time.sleep(.3)
    raise RuntimeError('Controller did not confirm '+op)


def fresh_start():
    s=read_status()
    frozen(s)
    need(not s['queue'],'Wait for the guest queue to finish before a clean start.')
    running(s,True)
    original=ledger()
    relay=s['relay']
    args=dict(head=relay['live_head'],batch=relay['batch'],ticket=relay['ticket'],build=relay['cycle']['selected'])
    need(args['head']==raw(KFT/'ledger.head').decode().strip(),'Ledger moved before reset')
    req=urllib.request.Request(URL+'/control',headers={'X-Lab-Key':raw(STORE/'ticket').decode().strip(),
        'Content-Type':'application/json'},data=json.dumps(dict(op='turn_reset',args=args)).encode())
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=35) as reply:
            answer=json.load(reply)
    except urllib.error.HTTPError as err:
        raise ValueError(json.loads(err.read(8192)).get('error','Reset declined')) from None
    check=dashboard()
    frozen(check)
    item=check['relay']
    current=item['cycle']
    need(current['reset_after']==relay['preview']['seq'] and item['batch']==answer['relay']['batch']
         and not item['history'] and not item['count'] and not current['current']
         and not current['qualification'] and not current['booted'] and current['selected']==s['bundle']
         and set(current['base'])=={'int_pow','int_sqrt','num_digits'} and current['next']=='native'
         and item['live_head']==args['head'] and ledger()==original,'Clean start readback failed. Keep paused.')
    if current['prior_recording']:print('Previous recording ·',current['prior_recording'])
    print('Reset confirmed · int_pow, int_sqrt, num_digits · zero builds or boots carried forward · HOLD')


def setup(files,fresh=False):
    """Return an idle lab to its previous state. Never resume an existing pause."""
    version,active,*_=variants(files)
    ledger()
    s=read_status()
    running(s,active,previous(version))
    if fresh:need(not s['queue'],'Let the guest queue finish before resetting.')
    reopen=s['phase']=='open'
    if reopen:s=owner_action('pause')
    frozen(s)
    marker=raw(GUARD)
    change(files,True)
    frozen(read_status())
    if fresh:
        with lock("turns-install.lock"),lock("gate"):
            fresh_start()
    # Optional input problems must not strand an otherwise usable installation.
    preferences=() if fresh else (('AGENTS.md',setup_rules),('RESEARCH.md delivery',setup_research))
    for name,prepare in preferences:
        try:prepare()
        except (ValueError,OSError) as exc:
            print('Skipped '+name+' setup · '+str(exc),file=sys.stderr)
    s=dashboard()
    running(s,True)
    if not fresh and not s['relay']['cycle'].get('research_every_turn'):
        print('Research keeps the once-per-agent-per-version default.',file=sys.stderr)
    if reopen and s['phase']=='paused' and raw(GUARD)==marker and marker.strip()==b'Paused by owner' and not s['engine']:
        owner_action('resume')
        print('Lab reopened. The worker will settle any saved failed check. No model batch was started.')
    else:
        print('Existing pause or Unreal guard preserved. Resume from the dashboard when ready.')


def prepare_source():
    name='linux-7.3.8.tar.xz'
    expected='92e118f37ec9971bb20f91144cc5907fac4af7899f60109681ce2462e0e22eec'
    folder=STORE/'cycle/inputs'
    project=HOME/'projects/kernel-foundry'
    paths=[folder,project,*(project/p for p in ('downloads','lab','sources','vendor','cache','upstream','out','out/downloads','out/cache','out/sources','distfiles','evidence/7.3.8','lab/downloads','lab/cache')),HOME/'.cache/kernel-foundry/downloads',HOME/'Downloads',HOME/'Documents',HOME/'projects',HOME/'.cache/kernel-foundry',HOME/'.local/share/kernel-foundry']
    for d in paths:
        p=d/name
        if p.is_file() and p.resolve()==p:
            with p.open('rb') as f:need(hashlib.file_digest(f,'sha256').hexdigest()==expected,'Local Linux archive pin differs. Preserved '+str(p))
            print('Verified existing Linux 7.3.8 source archive.')
            return
    need(folder.resolve()==folder and not os.path.lexists(folder/name),'Refusing to overwrite a source archive')
    folder.mkdir(parents=True,mode=0o700,exist_ok=True)
    need(shutil.disk_usage(folder).free>2*1024**3,'Less than 2 GiB of space for builds')
    print('Fetching the pinned Linux 7.3.8 source from kernel.org · 155 MiB',flush=True)
    with tempfile.NamedTemporaryFile(dir=folder) as f:
        with urllib.request.urlopen('https://cdn.kernel.org/pub/linux/kernel/v7.x/'+name,timeout=60) as resp:
            need(resp.geturl().startswith('https://'),'Unexpected source transport')
            while data:=resp.read(1024*1024):
                need(f.tell()+len(data)<=162697748,'Oversize source archive')
                f.write(data)
        f.flush();os.fsync(f.fileno());f.seek(0)
        need(hashlib.file_digest(f,'sha256').hexdigest()==expected,'Source digest mismatch. No archive installed.')
        os.link(f.name,folder/name);syncdir(folder)
    print('Verified local source archive. The builder stays offline.')

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    g=ap.add_mutually_exclusive_group(required=True)
    for arg in ('install','check','uninstall'):g.add_argument('--'+arg,action='store_true')
    ap.add_argument('--setup',action='store_true',help='With --install, pause if idle, prepare private rules, enable research every turn and restore an open lab')
    ap.add_argument('--fetch-source',action='store_true',help='With --install, reuse or download the SHA-256 pinned 7.3.8 tarball')
    ap.add_argument('--fresh',action='store_true',help='With --install --setup, start again at the original three helpers and retain history privately')
    a=ap.parse_args()
    need(not a.fresh or a.setup,'--fresh requires --install --setup')
    need(not a.setup or (a.install and not a.fetch_source),'--setup requires --install without --fetch-source')
    need(not a.fetch_source or a.install,'--fetch-source requires --install')
    need(os.getuid()!=0,'Run as your desktop user without sudo.')
    os.umask(0o077)
    files=load(sys.argv[0])
    if a.fetch_source:
        variants(files)
        frozen(read_status())
        ledger()
        prepare_source()
    if a.setup:setup(files,a.fresh)
    elif not a.check:change(files,a.install)
    else:ledger()
    version,active,*_=variants(files)
    s=dashboard()
    running(s,active,previous(version))
    print('Verified',version,'·',s['phase'],'·',s.get('pause_cause') or 'no saved cause','·',('Cycle 1.7' if active else ('Cycle '+previous(version) if previous(version) else 'original Turns')))
    if active:
        missing=s['relay']['cycle']['missing']
        if missing:print('Native builds need · '+', '.join(missing))
        if a.install and not a.setup:print('Open Foundry Lab from your menu when ready. Resume remains manual.')
if __name__=='__main__':
    try:main()
    except Exception as err:
        print('Setup stopped ·',err,file=sys.stderr)
        sys.exit(1)

