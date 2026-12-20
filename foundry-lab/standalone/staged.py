import os,sys,time,subprocess as sp,json,signal
from pathlib import Path
assert Path('/test.py').exists() and not (Path.home()/'.config/systemd/user').exists()
cmd=['/usr/bin/python3','-E','-s','-B','standby.py']
def invoke(*args,expect=0):
    p=sp.run(cmd+list(args)+['--json'],capture_output=True,text=True,timeout=100)
    if p.returncode!=expect:raise RuntimeError((args[0],p.returncode,p.stdout[:160],p.stderr[-180:]))
    return json.loads(p.stdout)
sys.path.insert(0,str(Path.cwd()))
import owner,turns,urllib.error

def controls():
    snapshot=owner.dashboard();r=snapshot['relay']
    valid=dict(head=r['live_head'],build=r['cycle']['selected'],batch=r['batch'],ticket=r['ticket'])
    for key in valid:
        try:owner.dashboard('turn_qualify',{**valid,key:'stale'})
        except urllib.error.HTTPError as err:assert err.code==400
        else:raise AssertionError('Accepted stale '+key)
    for change in [dict(heartbeat=0),dict(engine=True),dict(ready=False),dict(guard=True)]:
        try:turns.check_lab({**snapshot,**change})
        except (ValueError,RuntimeError):pass
        else:raise AssertionError('Accepted unhealthy controller')
    assert not owner.dashboard()['queue']
    for name in ['codex','claude']:
        assert turns.next_actor(name,name)==name and turns.next_actor('alternate',name)!=name
    print('PASS stale head, build, batch, ticket, heartbeat, Unreal, ledger and gate checks',flush=True)

for n in range(2):
    proc=sp.Popen(cmd+['serve'],stdout=sp.DEVNULL)
    try:
        for i in range(60):
            if proc.poll()!=None:raise RuntimeError('Controller exited')
            try:s=invoke('status');break
            except RuntimeError:time.sleep(.15)
        else:raise RuntimeError('No controller')
        time.sleep(.6);s=invoke('doctor');print('Doctor',s['phase'],s['installed'],s['running'],s['series'],s['entries'],flush=True)
        assert s['phase']=='paused' and not s['stale'] and not s['queue'] and not s['turn_active']
        import sqlite3
        with sqlite3.connect('file:'+str(Path.home()/'.local/state/foundry-lab/journal.sqlite')+'?mode=ro',uri=True) as db:
            failed=db.execute("select id from jobs where json_extract(data,'$.state')='failed' and json_extract(data,'$.kind')='qualification' and json_extract(data,'$.series')=? order by rowid desc limit 1",(s['series'],)).fetchone()
        if failed:
            d=invoke('diagnose','--latest');j=d['job_id'];assert j==failed[0]
            e=invoke('evidence','--job',j);print('Evidence pages',sum(a['pages'] for a in e['attempts']),flush=True)
            invoke('wait','--job',j,expect=1);invoke('report','--job',j)
        else:
            assert invoke('diagnose','--latest',expect=4)==dict(error='No failed qualification in this series',state='unavailable')
        invoke('qualify',expect=4)
        if n:break
        assert invoke('resume')['ready'];assert invoke('verify')['ready']
        check=sp.run(['/usr/bin/python3','-I','-S','-B','kft738_exchange.py','status'],input='{}',capture_output=True,text=True,timeout=20)
        assert check.returncode==0 and json.loads(check.stdout)['result']['ledger']['verified']
        assert invoke('pause')['phase']=='paused'
    finally:
        if proc.poll() is None:proc.terminate()
        assert proc.wait(timeout=65)==0
print('PASS staged restart and local read path')
# Create a rejected attempt newer than the archived qualification in this private copy.
if s['series']:turns.STATE=Path.home()/'.local/state/foundry-lab/cycle'/s['series']/'status.json'
turns.CLAIMS=turns.STATE.parent/'claims'
h=turns.head();tag='claude-'+h[:10]+'-0123456789'
previous=json.loads(turns.STATE.read_text()) if turns.STATE.exists() else turns.Relay.defaults()
previous.update(head=h,batch='0123456789abcdef',phase='held',attempt=tag,count=2,started=int(time.time()),qualified_job=None)
turns.atomic(turns.STATE,json.dumps(previous));turns.claim(h,tag,'rejected')
proc=sp.Popen(['/usr/bin/python3','-B','/fixtures.py'],stdout=sp.DEVNULL)
try:
    time.sleep(1);assert not any(invoke('doctor')['providers'].values());assert invoke('resume')['ready']
    assert owner.dashboard()['relay']['retry'], 'Earlier pass cleared a later failure'
    controls()
    invoke('turn','start','--provider','claude',expect=4)
    invoke('turn','start','--provider','codex',expect=4)
    invoke('qualify','--review-provider','alternate',expect=4)
    Path('/tmp/mode').write_text('slow')
    pending=invoke('qualify')['job_id']
    invoke('wait','--job',pending,'--timeout','0',expect=3)
    assert invoke('pause')['phase']=='paused'
    assert invoke('cancel','--job',pending)['state']=='cancelled'
    invoke('wait','--job',pending,expect=2)
    assert invoke('resume')['ready']
    print('PASS timeout, pause, cancel and resume',flush=True)
    for mode,expected in [('failure',1),('wrong',1),('success',0)]:
        Path('/tmp/mode').write_text(mode)
        job=invoke('qualify')['job_id'];assert job
        invoke('qualify',expect=4)
        result=invoke('wait','--job',job,'--timeout','25',expect=expected)
        a=result['attempts'];assert len({x['tag'] for x in a})==len(a)
        assert len(a)==(5 if mode=='failure' else 4) and result['verified_slots']==(3 if expected else 4)
        if expected:
            assert invoke('diagnose','--latest')['job_id']==job
            invoke('evidence','--job',job);invoke('report','--job',job)
        relay=owner.dashboard()['relay']
        if expected:assert relay['retry'] and relay['count']==2
        else:
            assert not relay['retry'] and not relay['claim'] and relay['count']==0 and relay['phase']=='off'
            assert relay['qualified_job']==job and relay['history']==previous['history']
            assert json.loads(turns.STATE.with_name('qualified-'+job+'.claim').read_text())['tag']==tag
            print('PASS prior pass and failures preserved retry, later 4/4 archived it and reset the count',flush=True)
        print('Synthetic',mode,'attempts',len(a),'verified slots',result['verified_slots'],flush=True)
    assert invoke('pause')['phase']=='paused'
finally:
    if proc.poll() is None:proc.terminate()
    assert proc.wait(timeout=65)==0
