"""Isolated end-to-end record test with a fake Codex executable and no Claude or KVM."""
from pathlib import Path
import sys,time,json,os
assert __file__=='/test.py' and not Path('/dev/kvm').exists() and not Path('/run/user').exists()
sys.path.insert(0,str(Path.cwd()))
import controller,turns,turn_worker as worker,cycle,run_control as control,host
from unittest.mock import patch
fake=Path('/tmp/codex')
fake.write_text('''#!/usr/bin/python3
import sys,json,pathlib
if '--help' in sys.argv:print('--ignore-user-config --output-last-message --ephemeral --output-schema --skip-git-repo-check --sandbox --restricted --tools --strict-mcp-config --permission-mode --no-session-persistence --output-format');sys.exit()
claude='--restricted' in sys.argv
if '--model' in sys.argv:assert sys.argv[sys.argv.index('--model')+1]==('sonnet' if claude else 'test-codex')
with open('/tmp/argv','a') as log:print(json.dumps(sys.argv[1:]),file=log)
p=json.loads(sys.stdin.read().splitlines()[-1]);op=p['cycle']['next'];item=p['cycle'].get('assignment');uid=item['id'] if item else op
file={'native':'Kbuild','crc16':'crc16.rs','crc7_be':'crc7_be.rs','finish':'check.json'}[op]
k,f=next((k,f) for k,f in p['files'].items() if f['file']=='cycle/'+file)
q=next(l.strip() for l in f['excerpts'][0]['text'].splitlines() if (uid in l if item else 14<len(l.strip())<180))
r=dict(case=next(iter(p['eligible_cases'])),action=op,helper='',body='',finding='Synthetic fixture validates '+uid,analysis='Synthetic isolated fixture for the controller. Only the controller checks these archived objects.',challenge='Check the archived object',question='What other evidence follows '+uid+'?',state='REPORTED',sources=[dict(id=k,quote=q)])
if claude:print(json.dumps(dict(type='result',subtype='success',is_error=False,modelUsage={'fixture-reported':{}},result=json.dumps(r))))
else:pathlib.Path('answer.json').write_text(json.dumps(r))
''');fake.chmod(0o700)
worker.locate=lambda name:str(fake) if name=='codex' else ''
real_run=worker.subprocess.run
def trace(*args,**kw):
    p=real_run(*args,**kw)
    if p.returncode and str(worker.EXCHANGE) in args[0]:print("Exchange failure",args[0][-1],p.returncode,p.stdout[:125],flush=True)
    return p
worker.subprocess.run=trace
original=worker.command
def local(*a):
    args,env,model=original(*a)
    return args[args.index(str(fake)):],env,model
worker.command=local
turns.INTERVAL=0
mode=os.environ['TEST_MODE']
cycle.kit.readiness=lambda:[]
lab=controller.Lab();r=lab.relay
server=controller.http.server.ThreadingHTTPServer(('127.0.0.1',controller.PORT),controller.HTTP);server.lab=lab
controller.background(server.serve_forever)
lab.worker=lambda:time.sleep(300)
lab.start()
for _ in range(200):
    if lab.phase=='paused':lab.resume()
    if lab.ready():break
    time.sleep(.05)
assert lab.ready() and not lab.book.jobs(True)
c=cycle.read_current();rows=turns.status_rows();cycle.verified_images(c,rows)
items=control.queue(c,rows)
for item in items:control.inspect(cycle.directory(c['tag'])/'out',item)
print('PASS actual archived checks',len(items),flush=True)
assert len(items)>=16
if mode=='unit':
    import inventory,standby
    objects=[(o,o[:-1]+'c',[(k,(1,0))]) for k,o in inventory.PILOT.items()]
    objects.extend([('a.o','a.c',[('local',(1,1)),('local.cold',(2,2)),('alias',(1,1))]),('b.o','b.c',[('local',(1,1))])])
    final=[(k,(1,i)) for i,k in enumerate(inventory.PILOT)]+[('local',(1,10)),('alias',(1,10)),('local.cold',(1,12)),('local',(1,13))]
    fixture=dict(reference='fixture');data=dict(key=fixture,**inventory.join(objects,final));assert len(data['originals'])==7
    assert inventory.credit(data,fixture,['int_pow']*2)['n']==1
    data['originals']+= [('c','x',i) for i in range(100000)]
    assert 0<float(inventory.credit(data,fixture,['int_pow'])['percent'])<.001
    def refuse(fn):
        try:fn()
        except ValueError:return
        raise AssertionError('Expected refusal')
    refuse(lambda:inventory.credit(data,'stale',[]));refuse(lambda:inventory.join(objects,final[:-1]))
    for n in (0,3,4,5):assert control.metrics(dict(c,result=dict(c['result'],linked=control.HELPERS[:n])) if n else None)['pilot']['percent']==20*n
    # Real ELF symbol join with a tiny synthetic archive and no kernel build.
    from subprocess import run
    root=Path('/tmp/inventory');root.mkdir()
    def tool(*argv):run(argv,cwd=root,check=True)
    for name,obj in inventory.PILOT.items():
        path=root/obj;path.parent.mkdir(parents=True,exist_ok=True)
        path.with_suffix('.c').write_text('int '+name+'(void){return 1;}')
        path.with_name('.'+path.name+'.cmd').write_text('source_'+obj+' := '+obj[:-1]+'c')
        tool('gcc','-c',obj[:-1]+'c','-o',obj)
        tool('ar','rcT','arch/x86/lib/lib.a' if name=='num_digits' else 'vmlinux.a',obj)
    tool('ld','-e','int_pow','-o','vmlinux',*inventory.PILOT.values())
    (root/'.config').write_text('synthetic fixture');image=root/'arch/x86/boot/bzImage';image.parent.mkdir();image.write_text('fixture only')
    result=dict(c['result'],config=host.sha(root/'.config'),images=dict(reference=host.sha(image)))
    frozen=inventory.freeze(root,result);assert frozen==inventory.freeze(root,result)
    assert inventory.summary(dict(result=result),{'num_digits'})['d']==5
    result['flags']='changed';assert 'reason' in inventory.summary(dict(result=result),{'num_digits'})
    print('PASS native fixture ELF and both thin archives, cache and toolchain mismatch')
    refuse(lambda:worker.freeze({'codex':'--unsafe'}));refuse(lambda:worker.preflight('claude'))
    assert worker.freeze()['claude']=='fable'
    for actor in ['claude','codex']:
        assert turns.next_actor('alternate',actor)!=actor
        with patch.object(worker,'locate',lambda a:str(fake)):
            for model in ('','example-name'):
                argv=original(actor,Path('/tmp'),lab.caps,{actor:model})[0]
                assert ('--model' in argv)==bool(model)
                if model:assert argv[argv.index('--model')+1]==model
    s=lab.status()|{'relay':r.public()};s['relay']['limit']=0
    assert standby.status(s)['remaining'] is None
    print('PASS aliases, duplicate locals, clones, stale identity, tiny fractions, pilot, client defaults, model argv and missing Claude');sys.exit()

if mode=='fresh-control':
    import fresh,shutil
    from turn_packet import ledger_receipt
    archive={}
    for row in rows[cycle.FLOOR:]:
        doc=ledger_receipt(turns.ROOT,row)
        if doc and doc['cycle']['status']=='linked':archive[doc['cycle']['stage']]=doc
    def replay(relay,folder,stage,h):
        d=archive[stage];source=cycle.directory(d['run']['id'])
        shutil.copytree(source/'out',folder/'out');shutil.copyfile(source/'build.log',folder/'build.log')
        print('Simulated builder · replay archived stage',stage,flush=True)
        return d['cycle']['result']
    cycle.kit.preflight=lambda:None;cycle.kit.execute=replay
    fresh.reset(r,dict(head=turns.head(),batch=r.d['batch'],ticket=r.ticket(),build=cycle.selection(lab)))
    assert not cycle.read_current()

caps=cycle.resources
cycle.resources=lambda:dict(caps(),kvm=True)
prior=turns.read_claim(turns.head())
args=dict(start='current',provider='codex',limit=16,head=turns.head(),retry=prior.get('tag',''),batch=r.d['batch'],models={'codex':'test-codex'})
if mode=='models':
    worker.locate=lambda name:str(fake)
    for route,limit,models in [('alternate',2,dict(codex='test-codex',claude='sonnet')),('claude',1,dict(claude='')),('codex',1,dict(codex=''))]:
        r.command('turn_start',dict(args,provider=route,limit=limit,models=models,batch=r.d['batch'],head=turns.head(),retry=turns.read_claim(turns.head()).get('tag','')))
        assert r.quiet.wait(30) and r.d['count']==limit,r.d['message']
        assert all(v['reported']==('fixture-reported' if v['actor']=='claude' else 'unreported') for v in r.d['verified'])
    argv=[json.loads(line) for line in Path('/tmp/argv').read_text().splitlines()]
    assert len(argv)==4 and [a[a.index('--model')+1] if '--model' in a else '' for a in argv]==['sonnet','test-codex','','']
    print('PASS alternate, explicit Claude and Codex, omitted --model and provider-reported IDs');sys.exit()
if mode=='dashboard':
    import owner
    def send_state():
        data=lab.status();relay=r.public();data.update(events=[],recent=[],relay=relay)
        relay.update(history=[],catalog={'codex':['test-codex'],'claude':['sonnet']},message='Previous Claude attempt reached its allowance.' if not relay['active'] and not relay.get('verified') else relay['message'])
        if relay.get('qualified_job'):
            assert not relay['retry'] and not relay['claim'] and relay['count']==0 and relay['phase']=='off'
            print('PASS clean next batch after verified qualification',flush=True)
        print('FRAME '+json.dumps(data),flush=True)
    send_state()
    request=json.loads(input())
    assert request['op']=='turn_start'
    values=request['args'];assert values['models']['codex']=='test-codex' and values['provider']=='codex' and values['limit']==16
    assert values['head']==args['head'] and values['batch']==args['batch']
    assert values['retry']==args['retry']
    print('Browser retry ID matches controller',bool(values['retry']),flush=True)
    owner.dashboard('turn_start',values)
    prev=-1
    while not r.quiet.wait(.15):
        if r.d['count']!=prev:prev=r.d['count'];send_state()
    send_state()
elif mode=='continuous':
    r.command('turn_start',dict(args,limit=0))
    for _ in range(1200):
        if not r.d['active'] or r.d['phase']=='idle_work':break
        time.sleep(.1)
    print(r.d['count'],r.d['phase'],r.d['message'][:145],flush=True)
    assert r.d['count']==20 and r.d['phase']=='idle_work'
    time.sleep(2);assert r.d['count']==20 and not lab.book.jobs(True)
    r.command('turn_extend',dict(head=turns.head(),batch=r.d['batch']))
    for _ in range(250):
        if r.d['count']==25 and r.d['phase']=='idle_work':break
        time.sleep(.1)
    assert r.d['count']==25 and not lab.book.jobs(True),r.d['message']
    print('PASS owner wake, five distinct parity dependency checks',flush=True)
    r.command('turn_stop',dict(batch=r.d['batch']));assert r.quiet.wait(4) and r.d['phase']=='stopped'
    print('PASS idle at 20 and stop after 25 unique turns');sys.exit()
if mode=='bounds':
    for n in (1,2,4,8,16):
        r.command('turn_start',dict(args,limit=n,retry=turns.read_claim(turns.head()).get('tag',''),head=turns.head(),batch=r.d['batch']))
        assert r.quiet.wait(60);print(n,r.d['count'],r.d['phase'],r.d['message'][:120],flush=True)
        assert r.d['count']==min(n,5) if n==16 else r.d['count']==n
        assert not lab.book.jobs(True)
    assert r.d['phase']=='incomplete'
    owner_batch=r.d['batch'];r.command('turn_resume',dict(batch=owner_batch,head=turns.head()))
    assert r.quiet.wait(30) and r.d['batch']==owner_batch and r.d['count']==10 and not lab.book.jobs(True),r.d['message']
    print('PASS incomplete resumed 5 to 10 without qualification');sys.exit()
if mode=='lost':
    original_exchange=worker.exchange
    def lost(name='status',**kw):
        result=original_exchange(name,**kw)
        if name=='note' and r.d['count']==15:raise ValueError('Interrupted after durable append')
        return result
    worker.exchange=lost
    r.command('turn_start',args);assert r.quiet.wait(120)
    worker.exchange=original_exchange
    assert r.d['phase']=='held' and r.d['count']==15 and r.public()['pending_result'],r.d['message']
    r=lab.relay=turns.Relay(lab)
    r.command('turn_resume',dict(batch=r.d['batch'],head=r.d['head']))
    assert r.quiet.wait(15) and len(Path('/tmp/argv').read_text().splitlines())==16
    print('PASS no replay after interrupted Exchange acknowledgement')
elif mode=='pause16':
    commit=turns.reconcile.commit
    def pause_after_commit(*a):
        commit(*a)
        if r.d['count']==16:r.finish.set()
    turns.reconcile.commit=pause_after_commit
    r.command('turn_start',args);assert r.quiet.wait(120)
    assert r.d['phase']=='stopped' and r.d['count']==16 and not lab.book.jobs(True),r.d['message']
    r.command('turn_resume',dict(batch=r.d['batch'],head=turns.head()))
    assert r.quiet.wait(10) and len(Path('/tmp/argv').read_text().splitlines())==16
    print('PASS stop after 16 and explicit qualification resume without another call')
elif mode!='dashboard':r.command('turn_start',args)
assert r.quiet.wait(180)
print(r.d['phase'],r.d['count'],r.d['message'][:180],flush=True)
assert r.d['count']==16 and len(lab.book.jobs(True))==1
job=cycle.auto_job(lab,r.d);assert job['state']=='queued' and not job['done']
assert cycle.end_batch(r,turns.read_rows()) and len(lab.book.jobs(True))==1
c=cycle.read_current()
assert len(control.queue(c,turns.read_rows()))==len(items)-(13 if mode=='fresh-control' else 16)
print('PASS 16 verified Codex receipts, one synthetic submission, idempotent acknowledgement, no boots')

assert r.public()['job_id']==job['id']
restart=turns.Relay(lab)
assert restart.public()['job_id']==job['id'] and len(lab.book.jobs(True))==1
assert all(v['requested']=='test-codex' and v['reported']=='unreported' for v in r.d['verified'])
job.update(state='failed',detail='Synthetic fixture only');lab.book.event('lab','Fixture failure','Private simulation only',job)
assert restart.public()['job_state']=='failed' and not restart.public()['cycle']['booted']
assert cycle.end_batch(restart,turns.read_rows()) and len([j for j in lab.book.jobs() if j.get('auto_batch')==r.d['batch']])==1
print('PASS restart, simulated failure, no resubmission and zero boot credit')
for change in [dict(series='stale'),dict(batch=''),dict(verified=r.d['verified'][:15]),dict(initial_build='wrong')]:
    assert not cycle.auto_eligible(dict(r.d,active=True)|change,c)
assert not cycle.auto_eligible(dict(r.d,active=True),c,True)
assert cycle.auto_eligible(dict(r.d,active=True),c)
print('PASS paused, stale, incomplete, unchanged build')
