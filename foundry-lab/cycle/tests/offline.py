"""Standalone checks using only the lab source and public baseline. No services, provider calls or boots."""
from pathlib import Path
import tempfile,sys,os,shutil,json,copy,subprocess,zipfile,types,hashlib
from itertools import product
here=Path(__file__).resolve().parents[1]
root=here.parent
assert __debug__,'Assertions required'
def rejects(fn):
    try:fn()
    except (ValueError,RuntimeError):return
    raise AssertionError('expected rejection')
archive=Path(sys.argv[1]).resolve() if len(sys.argv)==2 else root/'Foundry-Cycle.zip'
if not archive.exists():raise SystemExit('Run python3 -B cycle/pack.py first')
with tempfile.TemporaryDirectory(prefix='cycle-offline-') as tmp:
    h=Path(tmp)
    os.environ['HOME']=tmp
    app=h/'.local/share/foundry-lab'
    src=app/'src'
    state=h/'.local/state/foundry-lab'
    state.mkdir(parents=True)
    shutil.copytree(root/'ForgeLab/src',src,ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copytree(root/'ForgeLab/proof',app/'proof')
    for name in ('turn_worker.py','kft738_exchange.py'):
        shutil.copy(root/'lab-maint/after/src'/name,src/name)
    shutil.copytree(here/'stage/after/staged',app,dirs_exist_ok=True)
    sys.path.insert(0,str(src))
    import controller,cycle,host,runner,forge_build as kit
    assert host.STORE==state
    installer=types.ModuleType('installer')
    with zipfile.ZipFile(archive) as z:
        exec(compile(z.read('__main__.py'),'__main__.py','exec'),installer.__dict__)
    files=installer.load(archive)
    assert installer.variants(files)[:2]==('after-staged',True)
    assert kit.version() and not list(state.iterdir())
    controller.unreal=lambda:[]
    lab=controller.Lab()
    assert len(lab.relay.original)==3 and lab.coverage['archives']['C']==1137
    assert lab.phase=='open'
    host.atomic(host.GUARD,'Paused by owner')
    controller.unreal=lambda:['UnrealEditor']
    manual=controller.Lab()
    assert manual.phase=='paused' and manual.status()['pause_cause']=='owner'
    rejects(manual.resume)
    host.GUARD.unlink()
    assert controller.Lab().status()['pause_cause']=='unreal'
    controller.unreal=lambda:[]
    assert controller.Lab().status()['pause_cause']=='unreal'
    host.atomic(host.GUARD,'Recovered saved state')
    lab.book.event('lab','Pause requested','Unreal detected')
    lab.book.event('lab','Pause requested','Recovered saved state')
    assert controller.Lab().status()['pause_cause']=='unreal'
    print('PASS archive readback, helper census and durable pause reason')
    prev=[dict(seq=39,note='Can the seven R_X86_64_32S entries in int_sqrt be masked?')]+[dict(seq=i,note='Another observation.') for i in range(40,64)]
    assert cycle.previous_repeat('What ranges remain outside int_sqrt relocations?\nImplementation recorded.',prev)==39
    text=cycle.render({})['corrected.rs']
    assert '12345' in cycle.edit(text,'int_sqrt','12345')
    for body in ['x.isqrt()', 'unsafe {0}', 'loop {}','include_bytes!("a")','foo(x)','} fn x(){','extern {0}']:
        rejects(lambda:cycle.edit(text,'int_sqrt',body))
    count=0
    for cap,stop,changes,phase,same,batch in product((0,1,2,4,8,16),(False,True),(0,2),('linked','reviewed','held','blocked'),(False,True),('old','current')):
        c=dict(id='x',batch='current')
        d=dict(limit=cap,changes=changes,last_outcome=phase,batch=batch,initial_build='x' if same else 'z')
        ok=cap==16 and not stop and changes==2 and phase in ('linked','reviewed') and not same and batch=='current'
        assert cycle.auto_eligible(d,c,stop)==ok
        count+=1
    print('PASS repeat detection beyond 24 entries, bounded edits and',count,'automatic qualification decisions')
    res=dict(kvm=True,ram=31962,available=51000,hostram=63924,cpus=8,hostcpus=16,ids=list(range(8)))
    rejects(lambda:cycle.job_plan(res|dict(kvm=False)))
    (h/'.local/bin').mkdir(exist_ok=True)
    (h/'.local/bin/bindgen').touch()  # marker only, never executed
    cmd=kit.command(h,kit.PILOT,3,'a'*24,res,h/'source.tar.xz',Path('/usr'))
    for a in ['--network=none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--cpus=8','--memory=24576m']:
        assert a in cmd
    assert not any('/dev/kvm' in a or 'podman.sock' in a or ':/home' in a for a in cmd)
    assert all(cmd[i+1].split(':')[-1].startswith('ro,') for i,k in enumerate(cmd) if k=='-v')
    slots=cycle.job_plan(res)
    q=dict(kind='qualification',id='a'*12,actor='owner',head='b'*64,state='complete',detail='test only',plan=slots,done=[],attempts=[],bundle=lab.bundle,
        qualification=dict(tag='',config=lab.coverage['config'],images=lab.coverage['images'],helpers=lab.relay.original,automatic=False,build=lab.bundle))
    for slot,width in zip(slots,[2,2,11,11],strict=True):
        rec={}
        assert cycle.image_mount(q,slot,rec) is None
        q['done'].append(dict(arm=slot['arm'],rounds=slot['rounds'],layer='kvm',digest='fixture',width=width,pi_places=128,errors=0,warnings=0,build=rec['build'],image=rec['kernel']))
    assert runner.summarize(q)['promotion']=='HOLD' and runner.summarize(q)['rounds']==14
    for key,value in [('width',2),('pi_places',127),('warnings',1),('errors',1),('rounds',7),('image','wrong'),('layer','tcg'),('digest','mismatch')]:
        bad=copy.deepcopy(q)
        bad['done'][-1][key]=value
        rejects(lambda:runner.summarize(bad))
    cycle.snapshot(lab,q)
    assert cycle.public(lab.relay)['booted']==lab.relay.original
    marker=cycle.ROOT/'last-qualification.json'
    meta=kit.read(marker);meta['helpers'].append('invalid')
    marker.write_text(json.dumps(meta))
    assert 'error' in cycle.public(lab.relay)
    marker.unlink()
    print('PASS builder limits, 4-slot plan, 8 negative results and qualification receipt tamper checks. Synthetic, zero boot credit.')

    import review
    review.run(lab.book,h,rejects)
    import round3
    round3.run(lab,h,rejects)
    import round4
    round4.run(installer,h,rejects)
    import round5
    round5.run(h,rejects)
    import round6
    round6.run(h,rejects)
    import recovery
    recovery.run(lab,h,rejects)
    import round7
    round7.run(lab,h,rejects,installer)
    import round8
    round8.run(h)
    round8.release(h,installer)
    import round9
    round9.run(lab,h,rejects)
