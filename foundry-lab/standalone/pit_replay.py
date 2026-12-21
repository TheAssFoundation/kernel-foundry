"""Replay affected slots and historical build quartets in a private store only."""
import fcntl,json,os,secrets,shutil,sqlite3,subprocess,sys,tempfile,threading
from pathlib import Path
from types import SimpleNamespace
HOME=Path.home()
ROOT=Path(__file__).resolve().parents[2]
PLAN='742274f926ea20b86a4347e792d8cce0f361925b408eb3eb6daa84b9ad4edefc'

def idle():
    s=json.loads(subprocess.check_output([HOME/'.local/bin/foundry-lab','status','--json']))
    return s['phase']=='paused' and not any(s[k] for k in ('queue','worker','turn_active','stale'))

def replay(app):
    sys.path.insert(0,str(app/'src'))
    import host,runner,sweep,checks,quiet_boot,guest_clock,turns,cycle
    from host import demand,sha
    demand(idle(),'Requires paused idle Foundry')
    arch=sweep.ROOT/'25a83eda0115';old=sweep.read(arch/'plan.json')
    demand(sweep.key(old)==PLAN and old['bundle']==sha(app/'runtime.tar.gz'),'Wrong plan or bundle')
    base=ROOT/'out/pit';base.mkdir(exist_ok=True)
    lock=(base/'replay.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    dst=Path(tempfile.mkdtemp(dir=base,prefix='integrated-'));print(dst,flush=True)
    for name in ['logs','cycle']:(dst/name).mkdir()
    shutil.copyfile(host.STORE/'image.json',dst/'image.json')
    db=sqlite3.connect('file:'+str(host.STORE/'journal.sqlite')+'?mode=ro',uri=True)
    import fresh,journal
    book=journal.Journal.__new__(journal.Journal)
    book.db=db;book.lock=threading.RLock();book.verify()
    lab=SimpleNamespace(bundle=old['bundle'],coverage=sweep.read(app/'proof/coverage.json'),original=old['builds'][old['bundle']]['helpers'],running_digest=sha(app/'standalone.json'),book=book)
    fresh.bind(SimpleNamespace(lab=lab))
    current=json.loads(subprocess.check_output([HOME/'.local/bin/foundry-lab','status','--json']))
    demand(cycle.series_id()==current['series'] and cycle.selection(lab)==current['build'],'Selection outside live series')
    p=sweep.inputs(lab);db.close();demand(not p['issues'],str(p['issues']))
    originals={}
    for n in (5,95,175):
        r=sweep.read(arch/f'{n}.json');case=old['cases'][n]
        demand(r['state']=='failed' and r['case']==case and r['plan']==PLAN and 'Unable to calibrate against PIT' in r['error'] and sha(host.STORE/'logs'/(r['tag']+'.log'))==r['sha256'],'Original changed')
        demand(case in p['cases'] and p['builds'][case['identity']]['build']==r['build'],'Missing affected build');originals[sweep.key(case)]=r
    cases=[old['cases'][n] for n in (5,95,175)]
    cases.extend(c for c in p['cases'] if c['suite']=='qualification' and 'historical' in p['builds'][c['identity']]['proof'])
    demand(len(cases)==15,'Unexpected target count')
    p.update(cases=cases,clock=guest_clock.prepare(dst),scope='Diagnostic only, no promotion')
    sweep.save(dst/'plan.json',p);digest=sweep.key(p)
    runner.STORE=quiet_boot.STORE=sweep.STORE=dst
    # The private worker stops on removal of the real pause or creation of its own stop file.
    runner.GUARD=dst/'stop';stop=threading.Event()
    def monitor():
        while not stop.wait(.25):
            if not host.GUARD.exists() or runner.GUARD.exists() or host.unreal():stop.set()
    threading.Thread(target=monitor,daemon=True).start()
    results=[];seen=set()
    for n,case in enumerate(cases):
        demand(idle() and not stop.is_set() and p['head']==turns.head() and p['selection']==cycle.selection(lab),'Stop or selection change')
        slot=case['slot'];b=p['builds'][case['identity']];orig=originals.get(sweep.key(case))
        tag=secrets.token_hex(12);r=dict(tag=tag,plan=digest,slot=slot,case=case,step=n+1,original=orig and orig['tag'])
        job=dict(kind='qualification',frozen=True,bundle=p['bundle'],qualification=b,attempts=[],retry_policy='per-slot-v1',clock=p['clock'],clock_dir=dst)
        try:
            r['result']=runner.execute(slot,tag,stop,lambda *a:None,r,job)
            raw=(dst/'logs'/(tag+'.log')).read_text()
            if orig:demand(all(r[k]==orig[k] for k in ('build','kernel','config','image','start_control')),'Input drift')
            r['probes']=checks.probe_rows(b,slot,r,raw);r['state']='verified';sweep.verify_result(p,n,r,seen)
        except Exception as exc:
            r.update(state='failed',error=str(exc)[:240])
        finally:
            if 'command' in r:runner.halt(tag)
            sweep.save(dst/f'{n}.json',r);results.append(r)
            print(n+1,b['rows'],slot['arm'],r.get('state'),r.get('error',''),flush=True)
        if n==0 and r['state']=='failed':break
    stop.set();summary=sweep.summarize(p,results);sweep.save(dst/'summary.json',summary)
    demand(len(results)==15 and all(r['state']=='verified' for r in results),'Failed attempts retained')
    for row in summary:
        if set(row['rows']) & {80,81,82}:demand(row['boots']==4 and not row['untested'],'Missing direct checks')

if __name__=='__main__':
    if len(sys.argv)!=3 or sys.argv[1]!='--allow-kvm':sys.exit('Use --allow-kvm VERIFIED_INITIAL_BASE')
    import build
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as root:
        app=Path(root)/'app';build.build(Path(sys.argv[2]),app);replay(app)
