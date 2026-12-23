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
if '--model' in sys.argv:assert sys.argv[sys.argv.index('--model')+1]==(('opus' if pathlib.Path('/tmp/interrupted').exists() else 'sonnet') if claude else 'test-codex')
with open('/tmp/argv','a') as log:print(json.dumps(sys.argv[1:]),file=log)
p=json.loads(sys.stdin.read().splitlines()[-1]);op=p['cycle']['next'];item=p['cycle'].get('assignment') or p['cycle'].get('conversion');uid=item['id'] if item else op
file={'native':'Kbuild','crc16':'crc16.rs','crc7_be':'crc7_be.rs','finish':'check.json','convert':'conversion.json'}[op]
k,f=next((k,f) for k,f in p['files'].items() if f['file']=='cycle/'+file)
q=next(l.strip() for l in f['excerpts'][0]['text'].splitlines() if (uid in l if item else 14<len(l.strip())<180))
r=dict(case=next(iter(p['eligible_cases'])),action=op,helper='',body='',finding='Synthetic fixture validates '+uid,analysis='Synthetic isolated fixture for the controller. Only the controller checks these archived objects.',challenge='Check the archived object',question='What other evidence follows '+uid+'?',state='REPORTED',sources=[dict(id=k,quote=q)])
counter=pathlib.Path('/tmp/reject-first')
if counter.exists() and int(counter.read_text()):
    counter.write_text(str(int(counter.read_text())-1));r['sources']=[]
if claude:print(json.dumps(dict(type='result',subtype='success',is_error=False,modelUsage={'fixture-reported':{}},result=json.dumps(r))))
else:
    selected='test-codex' if '--model' in sys.argv else 'fixture-default'
    for line in ['OpenAI Codex v0.179.0','--------','workdir: /tmp','model: '+selected,'--------','user']:
        print(line,file=sys.stderr)
    pathlib.Path('answer.json').write_text(json.dumps(r))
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
if mode=='interrupted':
    # Only in the disposable clone. Host runs are mounted read-only.
    import copy
    Path('/tmp/interrupted').touch()
    worker.locate=lambda name:str(fake)
    r.scan_clients()
    before=copy.deepcopy(r.d)
    assert before['phase']=='stopped' and before['count']==len(before['verified'])==99
    assert before['checkpoint_at']==96 and before['provider']=='alternate' and before['limit']==0
    assert turns.read_claim(before['head'])['phase']=='interrupted'
    args=dict(batch=before['batch'],head=before['head'])
    def frame():
        if os.environ.get('CAPTURE'):
            data=lab.status();data.update(relay=r.public(),events=[],recent=[])
            print('FRAME '+json.dumps(data),flush=True)
    frame()
    if not r.public().get('resume_interrupted'):
        r.command('turn_resume',args)
        raise AssertionError('Missing explicit retry check')
    for bad in [args,dict(args,retry='stale')]:
        try:r.command('turn_resume',bad)
        except ValueError:pass
        else:raise AssertionError('Accepted stale retry')
    assert not Path('/tmp/argv').exists()
    commit=turns.reconcile.commit
    def stop_after(*a):
        commit(*a);r.finish.set()
    turns.reconcile.commit=stop_after
    req=dict(op='turn_resume',args=dict(args,retry=before['attempt']))
    if os.environ.get('CAPTURE'):assert json.loads(input())==req
    r.command(req['op'],req['args'])
    assert r.quiet.wait(60) and r.d['count']==100,r.d['message']
    assert r.d['verified'][:99]==before['verified'] and r.d['verified'][-1]['actor']=='claude'
    assert all(r.d[k]==before[k] for k in ('provider','models','batch','checkpoint_at','series','limit'))
    assert len(Path('/tmp/argv').read_text().splitlines())==1
    assert turns.Relay(lab).d['verified']==r.d['verified']
    frame()
    print('PASS interrupted 99 to 100, checkpoint 96 retained, one fake Claude call, restart and stale retry checks')
    sys.exit()
if mode=='history':
    import sweep,checks,checkpoints
    with patch.object(sweep,'resources',lambda:dict(host.resources(),kvm=True)):
        plan=sweep.inputs(lab)
    print('Archived gaps',[(x['row'],x['reason'][:100]) for x in plan['issues']],flush=True)
    assert not plan['issues'],plan['issues']
    old=[b for b in plan['builds'].values() if 'historical' in b['proof']]
    assert sorted(n for b in old for n in b['rows'])==[80,81,82]
    # Corrupt only the test reader's view of row 80. Never modify retained files.
    target=next(b for b in old if b['rows']==[80]);folder=cycle.directory(target['tag'])
    audit=cycle.kit.read(folder/'receipt.json')['cycle'];v=audit['result']
    twin=cycle.directory(target['proof']['historical']['reader_origin'])
    twins={v['manifest']:(twin,cycle.kit.verify_build(twin/'out',v['stage']))}
    for path in (folder/'pilot/recipe.sh',folder/'out/1/candidate/foundry_math.o'):
        assert path.is_file()
        def tamper(p):return '0'*64 if p==path else host.sha(p)
        with patch.object(sweep,'sha',tamper),patch.object(cycle.kit,'sha',tamper):
            try:sweep.historical(folder,audit,v,twins)
            except ValueError as e:assert 'Historical' in str(e)
            else:raise AssertionError('Accepted altered artifact')
    print('Historical matches' ,[(b['rows'],b['proof']['historical']['compared']) for b in old])
    builds=list(plan['builds'].values());assert plan['inventory'] and any(b['build']==lab.bundle for b in builds)
    assert {len(b['helpers']) for b in builds if b['tag']}=={3,4,5,6,7}
    assert len(plan['cases'])==58*len(builds)
    for b in builds:
        if not b['tag']:continue
        assert set(b['proof']['originals'])==set(b['helpers'])==set(b['proof']['linked'])
        for arm in ('candidate','corrected','reference'):
            slot=dict(layer='kvm',arm=arm);a={};image=cycle.image_mount(dict(frozen=True,qualification=b),slot,a)
            assert host.sha(image)==b['images'][arm]==a['kernel']
    assert cycle.read_current()==c and not Path('/tmp/argv').exists()
    d=dict(limit=0,count=0,verified=[],series=cycle.series_id(),batch='idle',head=rows[-1]['hash'],initial_build=c['id'],provider='codex',models={})
    cp=checkpoints.freeze(d,c,turns.next_actor('codex',rows[-1]['actor'].lower()),True)
    checkpoints.validate(dict(d,checkpoint=cp),c,rows)
    assert not checkpoints.due(dict(d,initial_checked=True),True)
    print('PASS replayed frozen inputs',len(builds),'sets',len(plan['cases']),'planned only. Empty idle selection bound once.')
    sys.exit()
if mode in ('bounds','continuous'):
    # Simulate delayed evidence availability independently of automatic parity discovery.
    later=control.EXTRA;control.EXTRA={}
items=control.queue(c,rows)
for item in items:control.inspect(cycle.directory(c['tag'])/'out',item)
print('PASS actual archived checks',len(items),flush=True)
# An exhausted live queue must not make the next regression impossible.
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
    import expansion
    pilot=dict(c,result=dict(c['result'],linked=list(control.HELPERS)))
    ext=expansion.queue(pilot,rows);assert ext['eligible'][0]['target']=='lcm' and len(ext['blocked'])==1
    extended=dict(c,result=dict(c['result'],linked=list(control.HELPERS)+['lcm']))
    assert expansion.queue(extended,rows)['eligible'][0]['target']=='lcm_not_zero'
    sixth=('/work/linux-7.3.8/lib/math/lcm.c','lib/math/lcm.o','lcm')
    base=dict(key=fixture,targets=data['targets'],originals=data['originals'][:24564]+[sixth])
    arm=dict(name='lcm',size=66,linked_sha256='a'*64)
    proof=dict(key=fixture,name='lcm',original=sixth,arms=dict(candidate=arm,corrected=arm))
    assert inventory.credit(base,fixture,control.HELPERS,[proof])['percent']=='0.02035416'
    assert inventory.credit(base,fixture,[*control.HELPERS,'lcm','lcm','extra'],[proof,proof])['percent']=='0.02442499'
    assert inventory.credit(base,fixture,[*control.HELPERS,'lcm'])['n']==5
    refuse(lambda:inventory.credit(base,fixture,['lcm'],[dict(proof,key='stale')]))
    print('PASS two staged originals, census identity and dropped replacement',flush=True)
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
    # Exercise real controller admission up to (but excluding) persistence and launch.
    # Freeze client discovery, external guards and host availability for this matrix.
    start_head=turns.head();status=lab.status();count=0
    with (patch.object(r,'save') as save,patch.object(lab.book,'event'),patch.object(lab,'status',return_value=status),
          patch.object(worker,'locate',return_value=str(fake)),patch.object(turns,'unreal',return_value=False),
          patch.object(turns.threading.Thread,'start') as launch,patch.object(turns,'read_claim',return_value={}),
          patch.object(turns.checkpoints,'bookmark',return_value=None),patch.object(cycle.kit,'readiness',return_value=['compiler missing'])):
        for provider in ('alternate','codex','claude'):
            for start in ('current','next'):
                for size in (0,1,2,4,8,16):
                    for repeat in range(1,17 if size else 2):
                        for end in ((True,False) if size else (False,)):
                            models=dict(codex='test-codex',claude='sonnet')
                            req=dict(head=start_head,start=start,provider=provider,models=models,retry='',batch=r.d['batch'],limit=size)
                            if size:req.update(batches=repeat,qualify=end)
                            r.command('turn_start',req);r.quiet.set();count+=1
                            frozen=save.call_args.kwargs
                            assert frozen['limit']==size*repeat and frozen['batch_size']==size and frozen['batches']==repeat
                            assert frozen['qualify']==end and frozen['models']==models and frozen['provider']==provider
                            assert control.automatic(frozen)==end
        assert count==save.call_count==launch.call_count==966 and not Path('/tmp/argv').exists()
    print('PASS 966 controller plans up to launch with read-only selection and absent compiler')
    print('PASS aliases, duplicate locals, clones, stale identity, tiny fractions, pilot, client defaults, model argv and missing Claude');sys.exit()

# Lock legacy relay regressions to the pilot. A fake client must never trigger a real rebuild.
if mode not in ('unit','converted','integrated','rollback'):cycle.expansion.queue=lambda *_:dict(eligible=[],blocked=[],exhausted=0)
seed=(mode in ('converted','integrated','rollback') and c['result']['stage']>5) or (len(items)<16 and mode!='fresh-control')
if mode=='fresh-control' or seed:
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
if seed:
    # Replay the pilot through the controller in a fresh isolated series. Never rewind the ledger.
    import runpy,threading,guest_recovery
    with patch.object(cycle.expansion,"queue",return_value=dict(eligible=[],blocked=[],exhausted=0)):
        r.command('turn_start',dict(args,limit=4,qualify=False))
        assert r.quiet.wait(90) and r.d['count']==4 and r.d['phase']=='complete' and not lab.book.jobs(True),r.d['message']
    c=cycle.read_current();assert c['result']['stage']==5
    rows=turns.status_rows()
    jid=cycle.qualification(r,rows,c['id'],False,dict(ticket=r.ticket(),batch=r.d['batch']))
    j=lab.book.get(jid);boot=runpy.run_path('/fixtures.py')['boot'];Path('/tmp/mode').write_text('success')
    for n,slot in enumerate(j['plan'],1):
        rec=dict(tag=os.urandom(12).hex(),step=n,slot=slot);j['attempts'].append(rec)
        result=boot(slot,rec['tag'],threading.Event(),None,rec,j);guest_recovery.accept_slot(j,rec,result)
        lab.book.event('lab','Synthetic pilot','Private fixture',j);cycle.snapshot(lab,j)
    assert j['state']=='complete' and len(j['summary']['helpers'])==5
    assert j['summary']['coverage']['complete'],j['summary']['coverage']['gaps']
    assert all(n<=cycle.FLOOR for rr in j['reconciliation']['archived_origins'].values() for n in rr)
    assert all(n>cycle.FLOOR for rr in j['reconciliation']['origins'].values() for n in rr)
    r.after_pass();args.update(batch=r.d['batch'],head=turns.head(),retry='')
    assert len(Path('/tmp/argv').read_text().splitlines())==4
    Path('/tmp/argv').rename('/tmp/pilot-argv')
    items=control.queue(c,rows);assert len(items)==(24 if mode in ('bounds','continuous') else 29)
    print('PASS seeded private pilot, four synthetic turns, four simulated slots',flush=True)
if mode=='evidence':
    serial=[v for v in items if v['check']=='serial']
    assert len(serial)>=16 and len({v['id'] for v in items})==len(items)
    view=cycle.public(r);configured=view['configured']
    print('PASS selected census',configured['n'],configured['d'],configured['percent'],'direct',len(view['booted']),flush=True)
    assert configured['n']==len(set(c['result']['linked']))
    # Exercise the maximum fixed plan with real assignment IDs, synthetic ledger heads.
    if len(items)>=256:
        history=[dict(id=i['id'],head=str(k),previous=c['id'],build=c['id'],status='reviewed') for k,i in enumerate(items[:256])]
        maximum=control.plan(dict(limit=16,batches=16,qualify=True))
        for n in range(1,257):
            state=dict(maximum,verified=history[:n],active=True,head=str(n-1),series='fixture',batch='fixture',count=n,initial_build=c['id'])
            assert control.eligible(state,c,'fixture')==(n==256)
        assert not control.eligible(dict(state,verified=history[:-1]+[dict(history[-1],id=history[0]['id'])]),c,'fixture')
        print('PASS 256 distinct audit IDs, synthetic chain eligible only at 256, duplicate rejected',flush=True)
    print('PASS distinct serial replays',len(serial),'object checks',len(items)-len(serial),flush=True)
    import sweep
    item=serial[0];path=sweep.ROOT/item['sweep']/f"{item['step']-1}.json"
    saved=path.read_bytes();a=json.loads(saved);a['result']['width']=99
    try:
        path.write_text(json.dumps(a))
        try:control.serial(item)
        except ValueError:pass
        else:raise AssertionError('Accepted changed sweep receipt')
    finally:path.write_bytes(saved)
    worker.locate=lambda name:str(fake)
    # Next deliberately waits for a new record. Stopping must not consume a client call.
    for provider in ('codex','claude','alternate'):
        r.command('turn_start',dict(args,start='next',retry='',provider=provider,batch=r.d['batch']))
        for _ in range(100):
            if r.d['phase']=='waiting':break
            time.sleep(.05)
        assert r.d['phase']=='waiting' and not Path('/tmp/argv').exists(),r.d['message']
        r.command('turn_stop',dict(batch=r.d['batch']));assert r.quiet.wait(5)
    print('PASS three Next routes waiting and stopped without calls',flush=True)
    args.update(batch=r.d['batch'],provider='alternate',models=dict(codex='test-codex',claude='sonnet'),qualify=True)
if mode=='batches':
    import subprocess
    busy=subprocess.CompletedProcess([],1,'{"error":"BlockingIOError during local exchange. Check pause, ledger and journal before retrying."}')
    ok=subprocess.CompletedProcess([],0,'{"result":{"verified":true}}')
    with patch.object(worker.subprocess,'run',side_effect=[busy,ok]) as call:
        assert worker.exchange('verify-ledger')['verified'] and call.call_count==2
    for name,error,n in [('verify-ledger',busy,4),('submit',busy,1),('verify-ledger',subprocess.CompletedProcess([],1,'{}'),1)]:
        with patch.object(worker.subprocess,'run',return_value=error) as call:
            try:worker.exchange(name)
            except ValueError:pass
            else:raise AssertionError('unexpected acceptance')
            assert call.call_count==n
    print('PASS transient and persistent verification lock, unknown failure, no write retry')
    Path('/tmp/reject-first').write_text('2')
    # The second plan must not inherit the manual policy of the first.
    for options in [dict(batches=2,limit=2,qualify=False),dict(batches=3,limit=1,qualify=True)]:
        r.command('turn_start',dict(args,**options))
        assert r.quiet.wait(70) and r.d['phase']=='complete',r.d['message']
        assert r.d['count']==options['limit']*options['batches']==len(r.d['verified'])
        assert len(lab.book.jobs(True))==int(options['qualify'])
        args.update(batch=r.d['batch'],head=turns.head(),retry='')
    assert len(Path('/tmp/argv').read_text().splitlines())==9
    assert len([e for e in lab.book.history(100) if e['label']=='Proposal rejected'])==2
    queued=cycle.auto_job(lab,r.d);assert queued['state']=='queued' and queued['turn_batch']==r.d['batch']
    assert len([e for e in lab.book.history(50) if e['label']=='Batch verified' and e.get('batch')==r.d['batch']])==2
    assert turns.Relay(lab).public()['job_id']==queued['id']
    print('PASS 2 × 2 manual, 3 × 1 automatic, seven verified, two rejected retries, one job and restart');sys.exit()
if mode=='boundary':
    import threading
    lab.caps['kvm']=True
    commit=turns.reconcile.commit
    def reserve(*a):
        commit(*a)
        if r.d['count']==1:
            lab.caps['kvm']=True
            s=lab.sweep.command('start',{});assert s['state']=='waiting'
    turns.reconcile.commit=reserve
    r.command('turn_start',dict(args,limit=2));assert r.quiet.wait(30)
    assert r.d['phase']=='sweep_wait' and r.d['count']==1,r.d['message']
    with patch.object(lab.sweep,'step',lambda:lab.sweep.update(state='incomplete',reason='Synthetic end')):
        assert lab.sweep.tick()
    for _ in range(250):
        if not r.d['active']:break
        time.sleep(.1)
    assert r.d['count']==2 and r.d['phase']=='complete' and len(Path('/tmp/argv').read_text().splitlines())==2,r.d['message']
    print('PASS sweep queued inside a turn, yielded once, resumed without overlap or extra calls');sys.exit()
if mode in ('converted','integrated','rollback'):
    import expansion,checks,inventory
    # Exercise the installed admission, Exchange, restart and verification paths in an offline copy.
    cycle.kit.preflight=lambda:None
    def forbidden(*a):raise AssertionError('Unexpected compiler fallback')
    cycle.kit.execute=forbidden
    if mode in ('integrated','rollback'):
        import runpy,checkpoints,guest_recovery,threading
        boot=runpy.run_path('/fixtures.py')['boot'];Path('/tmp/mode').write_text('success')
        r.command('turn_start',dict(args,limit=0));assert r.quiet.wait(160)
        assert r.d['count']==16 and r.d['phase']==checkpoints.WAIT,r.d['message']
        checkpoints.poll(r);j=cycle.auto_job(lab,r.d);assert j and len(j['qualification']['helpers'])==7,r.d['message']
        if mode=='rollback':
            assert r.d['good']['selection']['id']==c['id']
            j.update(state='failed',detail='Synthetic failure. No guest credit.')
            lab.book.event('lab','Synthetic failure','No live job',j);cycle.snapshot(lab,j)
            checkpoints.poll(r)
            for _ in range(1800):
                if not r.d['active'] or r.d['count']>=33:break
                time.sleep(.1)
            print('Rollback state',r.d['count'],r.d['phase'],r.d['message'][:140],flush=True)
            assert cycle.read_current()==c and r.d['count']>=33 and r.d['checkpoint_at']==32
            assert r.d['rollbacks'][-1]['job']==j['id'] and lab.book.get(j['id'])['state']=='failed'
            assert not lab.book.jobs(True) and not expansion.queue(c,turns.read_rows())['eligible']
            r.command('turn_stop',dict(batch=r.d['batch']));assert r.quiet.wait(25)
            print('PASS simulated failed checkpoint, verified prior image restored, candidate excluded, independent work past 32 without another submission');sys.exit()
        for n,slot in enumerate(j['plan'],1):
            tag=os.urandom(12).hex();rec=dict(tag=tag,step=n,slot=slot);j['attempts'].append(rec)
            result=boot(slot,tag,threading.Event(),None,rec,j);guest_recovery.accept_slot(j,rec,result)
            lab.book.event('lab','Synthetic recording','Isolated protocol test',j);cycle.snapshot(lab,j)
        assert j['state']=='complete' and len(j['summary']['helpers'])==7
        assert len(Path('/tmp/argv').read_text().splitlines())==16
        r=lab.relay=turns.Relay(lab);checkpoints.poll(r);checkpoints.poll(r)
        for _ in range(1600):
            if r.d['phase']=='idle_work' or not r.d['active']:break
            time.sleep(.1)
        print(r.d['phase'],r.d['message'],r.d['count'],flush=True)
        assert r.d['phase']=='idle_work' and r.d['count']==44 and r.d['checkpoint_at']==44
        assert len(Path('/tmp/argv').read_text().splitlines())==44 and not lab.book.jobs(True)
        assert len([x for x in lab.book.jobs() if x.get('auto_batch')==r.d['batch']])==1
        r.command('turn_stop',dict(batch=r.d['batch']));assert r.quiet.wait(10)
        print('PASS continuous through two retained conversions, synthetic four-slot completion, restart before resume, 44 unique turns and one checkpoint');sys.exit()
    for stage in (6,7):
        assert len(list((host.STORE/'cycle/retained').glob('*')))>stage-6
        r.command('turn_start',dict(args,limit=1,batch=r.d['batch'],head=turns.head(),retry=turns.read_claim(turns.head()).get('tag','')))
        assert r.quiet.wait(65);print(stage,r.d['count'],r.d['phase'],r.d['message'][:160],flush=True)
        assert r.d['count']==1 and r.d['phase']=='complete' and not lab.book.jobs(True)
        r=lab.relay=turns.Relay(lab);candidate=cycle.read_current();cycle.verified_images(candidate,turns.status_rows())
        assert candidate['result']['stage']==stage
        view=cycle.public(r);assert view['pilot']['n']==5 and view['configured']['n']==stage and not view['booted'],view.get('error')
        assert len(checks.reconcile(candidate,cycle.published(candidate))['mappings'])==stage
        print('PASS retained build verified after restart, new direct credit zero',stage,view['configured'],flush=True)
    sys.exit()
if mode=='models':
    folder=Path('/tmp/model-test');folder.mkdir()
    header='OpenAI Codex v0.179.0\n--------\nmodel: test-codex\n--------\nuser\n'
    for bad in ['', 'user\n'+header, header.replace('test-codex','other'), header+'model rerouted: test-codex -> other',
                header.replace('model:', 'model: extra\nmodel:'),header.replace('model: test-codex','')+'model: test-codex']:
        (folder/'client.err').write_text(bad)
        try:worker.codex_evidence(folder,'test-codex')
        except ValueError:continue
        raise AssertionError('Invalid model evidence accepted')
    (folder/'client.err').write_text(header+'model: forged')
    (folder/'client.json').write_text(json.dumps(dict(actor='codex',model='test-codex')))
    proof=worker.codex_evidence(folder,'test-codex')
    run=dict(requested='test-codex',reported='test-codex',model='test-codex',model_evidence=proof)
    assert worker.verify_codex(folder,run)['selected']=='test-codex'
    (folder/'client.err').write_text(header)
    try:worker.verify_codex(folder,run)
    except ValueError:pass
    else:raise AssertionError('Modified log accepted')
    worker.locate=lambda name:str(fake)
    for route,limit,models in [('alternate',2,dict(codex='test-codex',claude='sonnet')),('claude',1,dict(claude='')),('codex',1,dict(codex=''))]:
        r.command('turn_start',dict(args,provider=route,limit=limit,models=models,batch=r.d['batch'],head=turns.head(),retry=turns.read_claim(turns.head()).get('tag','')))
        assert r.quiet.wait(30) and r.d['count']==limit,r.d['message']
        assert all(v['reported']==('fixture-reported' if v['actor']=='claude' else ('fixture-default' if v['requested']=='CLI default' else 'test-codex')) for v in r.d['verified'])
    argv=[json.loads(line) for line in Path('/tmp/argv').read_text().splitlines()]
    assert len(argv)==4 and [a[a.index('--model')+1] if '--model' in a else '' for a in argv]==(['sonnet','test-codex'] if rows[-1]['actor'].lower()=='codex' else ['test-codex','sonnet'])+['','']
    print('PASS alternate, explicit Claude and Codex, omitted --model and provider-reported IDs');sys.exit()
if mode=='dashboard':
    import owner
    fixture_start=turns.stamp()
    def send_state():
        data=lab.status();relay=r.public();events=[{k:e[k] for k in ('at','actor','label','text')} for e in data['events'] if e['label'] in ('Batch accepted','Batch verified','Qualification queued','Qualification complete') and e.get('at','')>=fixture_start]
        data.update(events=events,recent=[],relay=relay)
        data['resources']['kvm']=True  # synthetic guest fixture
        relay.update(history=[],catalog={'codex':['test-codex'],'claude':['sonnet']},message='Previous Claude attempt reached its allowance.' if not relay['active'] and not relay.get('verified') else relay['message'])
        if relay.get('qualified_job'):
            assert not relay['retry'] and not relay['claim'] and relay['count']==0 and relay['phase']=='off'
            print('PASS clean next batch after verified qualification',flush=True)
        print('FRAME '+json.dumps(data),flush=True)
    send_state()
    request=json.loads(input())
    assert request['op']=='turn_start'
    values=request['args'];assert values['models']['codex']=='test-codex' and values['provider']=='codex' and values['limit']==8 and values['batches']==2 and values['qualify'] is True
    assert values['head']==args['head'] and values['batch']==args['batch']
    assert values['retry']==args['retry']
    print('Browser retry ID matches controller',bool(values['retry']),flush=True)
    owner.dashboard('turn_start',values)
    prev=-1
    while not r.quiet.wait(.15):
        if r.d['count']!=prev:prev=r.d['count'];send_state()
    send_state()
elif mode=='checkpoint':
    import checkpoints as cp
    before=cycle.last_qualification
    with patch.object(cp,'covered',return_value=False):
        r.command('turn_start',dict(args,limit=0));assert r.quiet.wait(100)
    assert r.d['phase']==cp.WAIT and r.d['count']==16 and not lab.book.jobs(True),r.d['message']
    assert len(Path('/tmp/argv').read_text().splitlines())==16
    r=lab.relay=turns.Relay(lab);cp.poll(r)
    assert len(lab.book.jobs(True))==1,r.d['message']
    job=cycle.auto_job(lab,r.d);assert job['checkpoint']==r.d['checkpoint']
    r=lab.relay=turns.Relay(lab);assert cycle.auto_job(lab,r.d)==job
    job.update(state='failed',detail='Simulated failure');lab.book.event('lab','Failure fixture','No boots',job)
    cp.poll(r);assert r.d['phase']=='held' and not lab.book.jobs(True),r.d['message']
    assert len(Path('/tmp/argv').read_text().splitlines())==16
    print('PASS durable yield, restart before admission, lost reply, one job, failure held without a provider call')
    d=dict(limit=0,verified=[],initial_build='seed',batch='simulated',series='offline',provider='alternate',models={'codex':'test-codex','claude':'sonnet'},checkpoint_at=0,active=True)
    image=dict(c,id='seed',batch='simulated');jobs=[];q={}
    for n in range(1,52):
        prev=image['id'];changed=n in (16,48,51)
        if changed:image=dict(image,id=str(n))
        d.update(head=str(n),count=n);d['verified'].append(dict(head=str(n),id=str(n),status='linked' if changed else 'reviewed',previous=prev,build=image['id']))
        if cp.due(d,n==51):
            d['checkpoint']=cp.freeze(d,image,'codex' if n%2 else 'claude',n==51)
            assert control.eligible(d,image,'offline') and not control.eligible(d,image,'offline',True)
            if not cp.covered(q,image):
                jobs.append(n);q=dict(build=image['id'],state='complete',coverage=dict(direct=image['result']['linked'],errors=[],untested=[]))
            d['checkpoint_at']=n
            assert not cp.due(d,True)
    assert jobs==[16,48,51];print('PASS simulated 51-turn cadence, due',jobs,'unchanged 32 skipped');sys.exit()
elif mode=='continuous':
    r.command('turn_start',dict(args,limit=0))
    for _ in range(1200):
        if not r.d['active'] or r.d['phase']=='idle_work':break
        time.sleep(.1)
    print(r.d['count'],r.d['phase'],r.d['message'][:145],flush=True)
    assert r.d['count']==len(items) and r.d['phase']=='idle_work'
    time.sleep(2);assert r.d['count']==len(items) and not lab.book.jobs(True)
    control.EXTRA=later
    r.command('turn_extend',dict(head=turns.head(),batch=r.d['batch']))
    for _ in range(250):
        if r.d['count']==len(items)+5 and r.d['phase']=='idle_work':break
        time.sleep(.1)
    assert r.d['count']==len(items)+5 and not lab.book.jobs(True),r.d['message']
    print('PASS owner wake, five distinct parity dependency checks',flush=True)
    r.command('turn_stop',dict(batch=r.d['batch']));assert r.quiet.wait(4) and r.d['phase']=='stopped'
    print('PASS idle and stop after all unique turns');sys.exit()
if mode=='bounds':
    for n in (1,2,4,8,16):
        r.command('turn_start',dict(args,limit=n,retry=turns.read_claim(turns.head()).get('tag',''),head=turns.head(),batch=r.d['batch']))
        assert r.quiet.wait(60);print(n,r.d['count'],r.d['phase'],r.d['message'][:120],flush=True)
        assert r.d['count']==min(n,len(items)-15) if n==16 else r.d['count']==n
        assert not lab.book.jobs(True)
    assert r.d['phase']=='incomplete'
    control.EXTRA=later
    owner_batch=r.d['batch'];r.command('turn_resume',dict(batch=owner_batch,head=turns.head()))
    assert r.quiet.wait(30) and r.d['batch']==owner_batch and r.d['count']==len(items)-15+5 and not lab.book.jobs(True),r.d['message']
    print('PASS incomplete resumed with five additional checks without qualification');sys.exit()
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
assert len(control.queue(c,turns.read_rows()))==(len(control.QUESTIONS | control.EXTRA)*5-13 if mode=='fresh-control' else len(items)-16)
print('PASS 16 verified fixture receipts, one synthetic submission, idempotent acknowledgement, no boots')

assert r.public()['job_id']==job['id']
restart=turns.Relay(lab)
assert restart.public()['job_id']==job['id'] and len(lab.book.jobs(True))==1
if mode=='evidence':
    pending=cycle.public(r)
    assert not pending['booted'] and pending['selected_direct']==view['selected_direct'] and pending['configured']==configured
    assert {v['id'] for v in r.d['verified']}=={i['id'] for i in items[:16]}
    assert [v['actor'] for v in r.d['verified']].count('claude')==8 and len(Path('/tmp/argv').read_text().splitlines())==16
    print('PASS alternating 16 after exhausted pilot, tamper refusal, restart, unique job',job['id']);sys.exit()
assert all(v['requested']=='test-codex' and v['reported']=='test-codex' for v in r.d['verified'])
if mode=='lost':
    state=dict(r.d,active=True)
    rows=turns.read_rows()
    control.verify_batch(state,c,rows,cycle.series_id())
    changed=[dict(v) for v in state['verified']]
    changed[-1]['reported']='wrong-model'
    try:control.verify_batch(dict(state,verified=changed),c,rows,cycle.series_id())
    except ValueError as exc:assert str(exc)=='Batch Codex model mismatch'
    else:raise AssertionError('Changed batch model accepted')
    print('PASS rejected changed batch model after recovery')
if mode=='dashboard':
    import runpy
    Path('/tmp/mode').write_text('pit')
    controller.runner.execute=runpy.run_path('/fixtures.py')['boot']
    controller.runner.halt=lambda tag:None  # synthetic worker has no Podman instance
    controller.background(lambda:controller.Lab.worker(lab))
    for _ in range(250):
        if r.d.get('qualified_job')==job['id']:break
        time.sleep(.1)
    print("Guest attempts",[(a["step"],a["status"],a.get("reason","")[:80]) for a in lab.book.get(job["id"])["attempts"]],flush=True)
    assert r.d.get('qualified_job')==job['id'] and lab.book.history(1)[0]['label']=='Qualification complete'
    assert len(lab.book.get(job['id'])['done'])==4 and len(Path('/tmp/argv').read_text().splitlines())==16
    assert [a['step'] for a in lab.book.get(job['id'])['attempts']]==[1,2,3,3,3,4]
    send_state();print('PASS automatic qualification through worker, two discarded PIT attempts, four synthetic slots, no extra provider call')
    import endurance
    q=cycle.last_qualification();req=dict(build=q['build'],receipt=q['receipt'],ticket=r.ticket(),seconds=604800)
    assert not endurance.eligible(dict(q,tests=3),cycle.read_current())
    # The worker's automatic sweep try starts one sweep for this build after qualification (sweep.automatic).
    # Endurance must refuse while a sweep is active, so check the real automatic start, then cancel the
    # sweep as the owner could, before the endurance gate is tested.
    import sweep as _sw,time as _t
    # The worker retries every sweep.AUTO_EVERY seconds; allow two tries so a first 'wait' cannot time the check out.
    _bid=cycle.read_current()['id'];_end=_t.time()+2*_sw.AUTO_EVERY+15
    # The fixture has no /dev/kvm. The controller refreshes lab.caps from resources() every few ticks, which used to
    # overwrite the kvm=True set earlier and made this check fail about one run in four ("KVM unavailable").
    import controller as _ctl
    _res=_ctl.resources;_ctl.resources=lambda:dict(_res(),kvm=True);lab.caps['kvm']=True
    def _auto():
        # The record appears only once the worker has made its try; a missing file means not yet.
        try:return _sw.read(_sw.AUTO)
        except FileNotFoundError:return {}
    while _t.time()<_end and not str(_auto().get(_bid,{}).get('state','')).startswith('started'):_t.sleep(.2)
    if not str(_auto().get(_bid,{}).get('state','')).startswith('started'):
        # Say why: the saved record, what the decision is right now, and the sweep's own state.
        lab.sweep.next_auto=0
        raise AssertionError('Automatic sweep did not start for the qualified build · record '+repr(_auto().get(_bid))+' · decision now '+repr(lab.sweep.automatic())+' · sweep '+repr({k:lab.sweep.state.get(k) for k in ('id','state','reason')})+' · selected '+repr(_bid)+' · keys '+repr(sorted(_auto())))
    assert lab.sweep.active(),'Automatic sweep recorded as started but not active'
    lab.sweep.command('cancel',{'id':lab.sweep.state['id']});assert not lab.sweep.active()
    _ctl.resources=_res
    # A cancelled sweep may leave a slot to clean up and the ticket may have rotated: wait for a truly idle worker
    # and use the current ticket, as the dashboard does after its next poll.
    _end=_t.time()+30
    while _t.time()<_end and (lab.pending or lab.sweep.active() or not r.quiet.is_set() or r.d['active'] or lab.stop.is_set()):_t.sleep(.2)
    _why=dict(pending=bool(lab.pending),sweep=lab.sweep.active(),quiet=r.quiet.is_set(),active=r.d['active'],stop=lab.stop.is_set(),ticket=req['ticket']==r.ticket())
    req['ticket']=r.ticket();print('Idle after cancel',_why,flush=True)
    print('PASS automatic sweep try started once for the qualified build, then cancelled for the endurance gate')
    with lab.lock,patch.object(host,'resources',lambda:dict(lab.caps,kvm=True)):
        lab.ui('endurance',req);j=lab.book.jobs(True)[0];assert j['kind']=='endurance'
        try:lab.ui('endurance',req)
        except (ValueError,RuntimeError):pass
        else:raise AssertionError('duplicate accepted')
        lab.ui('cancel',dict(job=j['id']));assert not lab.book.jobs(True)
    print('PASS gated endurance enqueue, duplicate refusal and cancel');sys.exit()
job.update(state='failed',detail='Synthetic fixture only');lab.book.event('lab','Fixture failure','Private simulation only',job)
assert restart.public()['job_state']=='failed' and not restart.public()['cycle']['booted']
assert cycle.end_batch(restart,turns.read_rows()) and len([j for j in lab.book.jobs() if j.get('auto_batch')==r.d['batch']])==1
print('PASS restart, simulated failure, no resubmission and zero boot credit')
for change in [dict(series='stale'),dict(batch=''),dict(verified=r.d['verified'][:15]),dict(initial_build='wrong')]:
    assert not cycle.auto_eligible(dict(r.d,active=True)|change,c)
assert not cycle.auto_eligible(dict(r.d,active=True),c,True)
assert cycle.auto_eligible(dict(r.d,active=True),c)
print('PASS paused, stale, incomplete, unchanged build')
