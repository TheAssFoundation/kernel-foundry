"""Paused application upgrade. Never restores data over a live ledger."""
from pathlib import Path
import os,sys,sqlite3,subprocess as sp,time,json,shutil,tempfile
from build import build,sha
home=Path.home();app=home/'.local/share/foundry-lab';state=home/'.local/state/foundry-lab'
units=home/'.config/systemd/user';lab='foundry-lab.service';proxy='foundry-mcp.service';drop=proxy+'.d/80-foundry-lab.conf'
sys.path.insert(0,str(app/'src'))
from owner import dashboard

def check(ok,msg):
    if not ok:raise RuntimeError(msg)
def ctl(*args):return sp.check_output(['systemctl','--user',*args],text=True).strip()
def standby():
    s=dashboard();r=s['relay']
    check(s['phase']=='paused' and s['guard'] and not (s['queue'] or s['worker'] or r['active'] or s['error']),'Need healthy paused idle controller')
    return r['cycle']['release'],r['live_head']
def returned():
    """After the swap. The restart rule (22 Dec 2026) may end the owner's pause when the service starts, and the
    automatic sweep try may begin, so accept a healthy controller that is paused or open."""
    s=dashboard();r=s['relay']
    check(s['phase'] in ('paused','open') and not s['error'],'Controller unhealthy after restart')
    return (r['cycle']['release'],r['live_head']),s['phase']
def journal():return sqlite3.connect((state/'journal.sqlite').as_uri()+'?mode=ro',uri=True)
def attempts():
    with journal() as db:return {i:[a['tag'] for a in json.loads(data)['attempts']] for i,data in db.execute('select id,data from jobs')}
def unit_state(name):return ctl('show',name,'-p','ActiveState','-p','UnitFileState','-p','FragmentPath','-p','DropInPaths')
def snapshot(root):
    old,head=standby();check(old=='1.8.2','Only 1.8.2 is supported')
    meta=json.loads((state/'installation.json').read_text())
    for n in (lab,drop):check(sha(units/n)==meta['hashes'][str(units/n)],'Unit pin differs')
    info=dict(head=head,attempts=attempts(),services={n:unit_state(n) for n in (lab,proxy)})
    check('ActiveState=inactive' in info['services'][proxy],'Pause the proxy first')
    for n in (lab,drop,proxy):
        dest=root/'units'/n;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(units/n,dest)
    mirrors=[p for p in (home/'Documents/KernelFoundryTesting',home/'projects/Kernel-foundry/KernelFoundryTesting') if p.is_dir()]
    check(len(mirrors)==1 and mirrors[0].resolve()==mirrors[0] and sha(mirrors[0]/'baseline.json')==sha(state/'KernelFoundryTesting/baseline.json'),'Ambiguous mirror')
    for src,name in [(state,'state'),(mirrors[0],'mirror')]:
        shutil.copytree(src,root/name,symlinks=True,ignore=shutil.ignore_patterns('*.key','ticket','*.lock','lock','gate','journal.sqlite*','*.pem','*.env'))
    with journal() as db,sqlite3.connect(root/'state/journal.sqlite') as dest:
        db.backup(dest);check(dest.execute('pragma integrity_check').fetchone()==('ok',),'Bad journal copy')
    (root/'before.json').write_text(json.dumps(info));return info

def swap(target,save,info,version):
    check(not save.exists() and target.is_dir() and not target.is_symlink(),'Unsafe application path')
    check(standby()[1]==info['head'] and attempts()==info['attempts'],'Changed ledger or job history')
    ctl('stop',lab)
    try:
        check((state/'paused').exists() and attempts()==info['attempts'],'Pause changed during cutover')
        app.rename(save);target.rename(app);ctl('start',lab)
        for _ in range(120):
            try:
                got,phase=returned()
                if got==(version,info['head']):break
            except Exception:pass
            time.sleep(.25)
        else:raise RuntimeError('Controller did not return with the expected version and ledger head')
        check(attempts()==info['attempts'],'Attempt history changed')
        if version=='1.12.4':sp.run([home/'.local/bin/foundry-lab','doctor','--json'],check=True,stdout=sp.DEVNULL)
        print('Verified',phase,version,'same head and attempts',len(info['attempts']),'jobs',flush=True)
    except BaseException:
        ctl('stop',lab)
        if save.exists():
            if app.exists():app.rename(target)
            save.rename(app)
        ctl('start',lab);raise
if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1:]==['upgrade']:
        root=Path(tempfile.mkdtemp(prefix='foundry-backup-',dir=state.parent));print('Backup',root,flush=True)
        build(app,root/'stage');info=snapshot(root)
        swap(root/'stage',root/'original',info,'1.12.4')
        swap(root/'original',root/'stage',info,'1.8.2')
        swap(root/'stage',root/'original',info,'1.12.4')
    elif len(sys.argv)==3 and sys.argv[1]=='refresh':
        base=Path(sys.argv[2]).resolve(strict=True)
        check(base.parent==state.parent and base.name.startswith('foundry-backup-'),'Unexpected backup')
        check(standby()[0] in ('1.9.0','1.10.0','1.11.0','1.11.1','1.11.2','1.11.3','1.11.4','1.11.5','1.11.6','1.11.7','1.11.8','1.11.9','1.11.10','1.12.0','1.12.1','1.12.2','1.12.3','1.12.4'),'Expected standalone install')
        root=Path(tempfile.mkdtemp(prefix='foundry-backup-',dir=state.parent));print('Backup',root,flush=True)
        build(base/'original',root/'stage')
        info=dict(head=standby()[1],attempts=attempts())
        with journal() as db,sqlite3.connect(root/'journal.sqlite') as dest:db.backup(dest)
        (root/'before.json').write_text(json.dumps(info))
        swap(root/'stage',root/'original',info,'1.12.4')
    elif len(sys.argv)==3 and sys.argv[1]=='rollback':
        root=Path(sys.argv[2]).resolve(strict=True);check(root.parent==state.parent and root.name.startswith('foundry-backup-'),'Unexpected backup')
        info=json.loads((root/'before.json').read_text())
        if (root/'original/standalone.json').exists():
            swap(root/'original',root/'stage',dict(head=standby()[1],attempts=attempts()),json.loads((root/'original/standalone.json').read_text())['version']);sys.exit()
        check((units/proxy).is_file() and (units/drop).is_file(),'Restore backed-up proxy units first')
        swap(root/'original',root/'stage',info,'1.8.2')
    else:raise SystemExit('Use upgrade or rollback BACKUP')
