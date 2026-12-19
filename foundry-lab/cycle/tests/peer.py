"""Run inside integration.py's temporary controller and fixture account only."""
import retry_guard
import turn_packet
assert host.HOME==H and H.name.startswith('offline-foundry-')
case=sys.argv[sys.argv.index('--peer')+1]
def resolve(action):
    v=ui()['relay']
    issue=v['resolution']
    assert issue and issue['action']==action,v['message']
    request=dict(issue,batch=v['batch'],ticket=v['ticket'])
    reject(lambda:ui('turn_resolve',dict(request,ticket='stale')))
    reject(lambda:ui('turn_resolve',request,True))
    return request
def selected():
    current=flow.read_current()
    if not current:return 0
    flow.validate(current,R.status_rows())
    return current['result']['stage']
def check_next():
    start(1)
    finish('complete')
    assert selected()==4 and len(calls())==2
    assert r.d['count']==r.d['changes']==1
    assert len({event['head'] for event in r.d['history']})==2
    assert [e['cycle']['action'] for e in r.d['history']]==['crc16','native']
    assert R.status_rows()[-1]['seq']==p['entries']+2
if case in ('fresh','fresh-paused','fresh-blocked'):
    import fresh, reconcile, types, zipfile
    start(2)
    finish('complete')
    assert selected()==4 and len(r.d['history'])==2
    old=flow.read_current()
    saved=flow.CURRENT.read_bytes()
    # A real held selection plus a failed manual qualification. No guests are launched.
    ui('turn_qualify',qual_args())
    job=lab.book.jobs(True)[0]
    reject(lambda:ui('turn_reset',qual_args()))
    assert not r.series
    tag='d'*24
    arm=job['plan'][0]
    attempt=dict(slot=arm,step=1,tag=tag,reason='Boot expected once, got 0',exit=0,
                 status='failed',forced_stop=False)
    flow.image_mount(job,arm,attempt)
    serial=STORE/'logs'/(tag+'.log')
    serial.write_text('KF6_EULER pid=2 value=314159\nKF6_EULER_DONE\nKF CHILD /euler code=0 signal=0\n')
    attempt['sha256']=host.sha(serial)
    job.update(state='failed',attempts=[attempt],detail=attempt['reason'])
    lab.book.event('lab','Check saved without credit',job['detail'],job)
    flow.snapshot(lab,job)
    if case=='fresh-blocked':
        mode('failbuild')
        start(1)
        finish('held')
        assert R.status_rows()[-1]['state']=='BLOCKED'
        mode('pass')
    n=len(calls())
    durable=R.status_rows()
    before=qual_args()
    reject(lambda:ui('turn_reset',before,True))
    for name in ('head','batch','ticket','build'):
        reject(lambda:ui('turn_reset',dict(before,**{name:'wrong'})))
    for field,value in [('engine',['UnrealEditor']),('busy',dict(id='x')),('pending',{tag})]:
        old_value=getattr(lab,field)
        setattr(lab,field,value)
        reject(lambda:ui('turn_reset',before))
        setattr(lab,field,old_value)
    assert flow.read_current()==old and not r.series
    if case=='fresh-paused':
        installer=types.ModuleType('test_install')
        with zipfile.ZipFile('Foundry-Cycle.zip') as z:
            exec(compile(z.read('__main__.py'),'__main__.py','exec'),installer.__dict__)
        lab.pause('Paused by owner')
        wait(lambda:lab.phase=='paused')
        installer.fresh_start()
        assert lab.phase=='paused' and not lab.online and host.GUARD.exists()
        lab.stop.clear();lab.phase='open';lab.online=True;host.GUARD.unlink()
    else:ui('turn_reset',before)
    now=ui()['relay'];info=now['cycle']
    assert info['reset_after']==len(durable) and 'Euler completed' in info['prior_recording']
    assert not now['history'] and not now['changes'] and not now['count'] and not now['claim']
    assert not info['current'] and info['next']=='native' and not info['booted'] and not info['qualification']
    assert info['selected']==lab.bundle and set(info['base'])==set(flow.MATH)
    assert R.status_rows()==durable and lab.book.get(job['id'])==job
    assert (flow.ROOT/'current.json').read_bytes()==saved and host.sha(serial)==attempt['sha256']
    assert len(calls())==n and not lab.book.jobs(True)
    reject(lambda:ui('turn_reset',before))
    reject(lambda:ui('turn_qualify',before))
    reject(lambda:ui('turn_start',dict(args(1),batch=before['batch'])))
    key=r.series
    ui('turn_reset',qual_args())
    assert r.series==key
    # A clean controller reload must never import the most recent linked historical build.
    r=lab.relay=R.Relay(lab)
    assert r.series==key and not selected()
    flow.CURRENT.write_bytes(saved)
    reject(flow.read_current)
    flow.CURRENT.unlink()
    active_q=flow.CURRENT.with_name('last-qualification.json')
    active_q.write_bytes((flow.ROOT/active_q.name).read_bytes())
    reject(flow.last_qualification)
    active_q.unlink()
    reconcile.require_settled(durable,lab.book)
    altered=[*durable[:-1],dict(durable[-1],hash='0'*64)]
    reject(lambda:fresh.marker(lab.book,altered))
    start(1)
    finish('complete')
    assert selected()==3 and len(calls())==n+1 and len(r.d['history'])==1
    new=R.status_rows()
    assert new[:-1]==durable
    result=turn_packet.ledger_receipt(ROOT,new[-1])
    sent=json.loads((flow.directory(result['run']['id'])/'request.txt').read_text().split('\n')[-1])
    assert result['run']['reset_chain']==key['chain'] and not result['cycle']['previous']
    assert sent['cycle']['next']=='native' and sent['previous_handoff']==fresh.QUESTION
    assert not sent['previous_review'] and not sent['cycle'].get('failure')
    assert 'qualification_failure' not in sent['cycle'] and not sent['cycle'].get('prior_incident')
    assert not any(x['note'] for x in sent['recent']) and old['id'] not in json.dumps(sent)
    assert not any('inbox/shared/' in x['file'] for x in sent['files'].values())
    r=lab.relay=R.Relay(lab)
    assert selected()==3
    start(1)
    finish('complete')
    assert selected()==4 and len(calls())==n+2 and len(r.d['history'])==2 and lab.book.verify()
    ui('turn_qualify',qual_args())
    next_job=lab.book.jobs(True)[0]
    assert next_job['series']==flow.series_id() and next_job['qualification']['build']==flow.read_current()['id']
    assert next_job['state']=='queued' and not flow.last_qualification()
    next_job.update(state='failed',detail='Test failure before any boot')
    lab.book.event('lab','Check saved without credit',next_job['detail'],next_job)
    flow.snapshot(lab,next_job)
    assert flow.last_qualification()['job']==next_job['id']
    assert flow.last_qualification()['tests']==0 and lab.book.get(job['id'])==job
    print('PASS '+case+' reset, idle and owner guards, unchanged ledger, preserved failed recording, two reloads, native then crc16')
    sys.exit(0)
if case=='euler':
    # The owner has four linked helpers, a blocked manual qualification, and no live worker.
    import runner
    start(2)
    finish('complete')
    assert selected()==4
    ui('turn_qualify',qual_args())
    jid=lab.book.jobs(True)[0]['id']
    replay=[]
    def missing(slot,tag,stop,progress,rec,job):
        replay.append(tag)
        flow.image_mount(job,slot,rec)
        rec.update(exit=0,forced_stop=False)
        one='KF BEGIN tag='+tag+' pid=1 release=7.3.8-kf-pair cpus=2 usable=776364032'
        text=one+'\nKF6_EULER_DONE\nKF CHILD /euler code=0 signal=0\n'
        (STORE/'logs'/(tag+'.log')).write_text(text)
        raise runner.Fault('Pi EULER expected once, got 0')
    runner.execute=missing
    threading.Thread(target=lab.worker,daemon=True).start()
    wait(lambda:not lab.book.jobs(True))
    assert len(replay)==2 and len(set(replay))==2
    saved=lab.book.get(jid)
    assert saved['state']=='failed' and not saved['done'] and len(saved['attempts'])==2
    assert ui()['relay']['cycle']['booted']==[] and not ui()['worker'] and not ui()['queue']
    assert len(calls())==2 and R.status_rows()[-1]['hash']==saved['head']
    start(1)
    finish('complete')
    assert selected()==5 and len(calls())==3
    record=R.status_rows()[-1]
    doc=turn_packet.ledger_receipt(ROOT,record)
    sent=json.loads((flow.directory(doc['run']['id'])/'request.txt').read_text().split('\n')[-1])
    assert sent['cycle']['qualification_failure']['diagnosis']['hits']['child']==1
    assert lab.book.verify()
    print('PASS active worker replayed once, preserved both failures, and allowed the next helper')
    # In a fresh synthetic job, slot 2 loses one line. Keep the earlier slot
    # and require four separate successful results for a completed snapshot.
    attempts=[]
    def once(slot,tag,stop,progress,rec,job):
        attempts.append(rec['step'])
        if attempts==[1,2]:return missing(slot,tag,stop,progress,rec,job)
        flow.image_mount(job,slot,rec)
        rec.update(exit=0,forced_stop=False)
        return dict(arm=slot['arm'],layer=slot['layer'],build=rec['build'],image=rec['kernel'],
                    width=11 if slot['arm']=='corrected' else 2,rounds=slot['rounds'],
                    errors=0,warnings=0,pi_places=128,digest='synthetic')
    runner.execute=once
    ui('turn_qualify',qual_args())
    wait(lambda:not lab.book.jobs(True))
    complete=flow.last_qualification()
    assert attempts==[1,2,2,3,4] and complete['state']=='complete' and complete['tests']==4
    assert [a['status'] for a in lab.book.get(complete['job'])['attempts']]==[
        'verified','failed','verified','verified','verified']
    assert lab.book.get(jid)==saved and lab.book.verify()
    assert len(calls())==3 and R.status_rows()[-1]==record
    print('PASS synthetic retry kept slot one, repeated slot two and completed four slots with five attempts')
elif case=='v1':
    # Recreate the original failure with the exact packaged v1 relay, packet and
    # Cycle sources, then discard that relay and start the upgraded one.
    import types, zipfile
    prior={k:sys.modules[k] for k in ['turn_packet','cycle','turns']}
    with zipfile.ZipFile('Foundry-Cycle.zip') as z:
        files=json.loads(z.read('manifest.json'))[level+'-staged-cycle1']['base']
        for name in prior:
            obj=types.ModuleType(name)
            sys.modules[name]=obj
            path='src/'+name+'.py'
            exec(compile(z.read('files/'+files[path]),path,'exec'),obj.__dict__)
    try:
        v1=sys.modules['turns']
        r=lab.relay=v1.Relay(lab)
        edited=mirror.OWNER/'README.md'
        original=edited.read_bytes()
        edited.write_bytes(b'preserve')
        start(1)
        finish('held')
        assert selected()==0 and len(calls())==1 and 'Documents' in r.d['message'],r.d['message']
        assert R.status_rows()[-1]['seq']==p['entries']+1
        assert edited.read_bytes()==b'preserve'
        # Simulate resolution by the owner in this test copy only.
        edited.write_bytes(original)
    finally:
        sys.modules.update(prior)
        r=lab.relay=R.Relay(lab)
    check_next()
elif case=='mirror':
    edited=mirror.OWNER/'README.md'
    edited.write_bytes(b'owner edits')
    for stage in (3,4):
        start(16)
        finish('held')
        assert selected()==stage and r.d['changes']==1 and r.d['count']==1,r.d['message']
        assert 'Documents' in r.d['message'] and edited.read_bytes()==b'owner edits'
        assert len(calls())==stage-2 and R.status_rows()[-1]['seq']==p['entries']+stage-2
elif case=='blocked':
    mode('failbuild')
    start(16)
    finish('held')
    failed=R.head()
    assert 'maintainer' in r.d['message'] and 'Simulated bad compiler flags' in r.d['message'],r.d['message']
    assert R.status_rows()[-1]['state']=='BLOCKED' and selected()==0
    start(1)
    finish('held')
    assert R.head()==failed and len(calls())==1 and 'already blocked' in r.d['message'],r.d['message']
    mode('pass')
    retry_guard.environment=lambda:'f'*64
    start(1)
    finish('complete')
    assert selected()==3 and len(calls())==2
elif case=='crc-blocked':
    start(1)
    finish('complete')
    mode('failbuild')
    start(1)
    finish('held')
    row=R.status_rows()[-1]
    assert selected()==3 and row['state']=='BLOCKED'
    saved=R.head()
    built=[]
    def forbidden(*a):
        built.append(True)
        raise AssertionError('repeated identical build')
    kit.execute=forbidden
    mode('pass')
    start(1)
    finish('held')
    assert 'already blocked' in r.d['message'] and not built and R.head()==saved,r.d['message']
    assert selected()==3 and len(calls())==2
elif case=='missing':
    old_agent=lab.agent
    def missing(op,args):
        if op=='note':raise ValueError('test before journal')
        return old_agent(op,args)
    lab.agent=missing
    start(1)
    finish('held')
    lab.agent=old_agent
    saved=R.status_rows()[-1]
    assert saved['seq']==p['entries']+1 and selected()==0,r.d['message']
    start(1)
    finish('held')
    assert str(saved['seq']) in r.d['message'] and 'Missing journal' in r.d['message'],r.d['message']
    assert len(calls())==1 and R.head()==saved['hash'] and selected()==0
    reject(lambda:ui('turn_qualify',qual_args()))
elif case in ('pause','timeout','outcome','log','no-claim'):
    old_exchange=client.exchange
    def cut(name='status',**kw):
        ack=old_exchange(name,**kw)
        if name=='note' and ack.get('journal') is True:
            if case=='pause':lab.pause('Unreal detected')
            else:raise TimeoutError('fixture lost ack')
        return ack
    client.exchange=cut
    start(1)
    finish('stopped' if case=='pause' else 'held')
    client.exchange=old_exchange
    if case=='pause':
        wait(lambda:lab.phase=='paused')
        assert host.GUARD.is_file() and len(calls())==1
        # Simulate an explicit owner resume only inside this disposable fixture.
        lab.phase='open';lab.stop.clear();lab.online=True;host.GUARD.unlink()
    row=R.status_rows()[-1]
    assert selected()==0 and row['seq']==p['entries']+1,r.d['message']
    folder=flow.directory(R.read_claim(row['prev'])['tag'])
    reject(lambda:ui('turn_qualify',qual_args()))
    if case in ('outcome','log','no-claim'):
        if case=='no-claim':R.receipt_path(row['prev']).unlink()
        else:(folder/('outcome.json' if case=='outcome' else 'build.log')).write_text('{}')
        start(1)
        finish('held')
        assert 'Ledger #'+str(row['seq']) in r.d['message'],r.d['message']
        assert len(calls())==1 and selected()==0 and R.head()==row['hash']
    else:check_next()
elif case=='published':
    actual=flow.publish
    def cut_after(*args):
        actual(*args)
        raise RuntimeError('fixture interruption after current.json')
    flow.publish=cut_after
    start(1)
    finish('held')
    flow.publish=actual
    assert selected()==3 and r.d['count']==0
    reject(lambda:ui('turn_qualify',qual_args()))
    check_next()
elif case=='long':
    for exe in (b/'codex',b/'claude'):
        exe.write_text(exe.read_text().replace("if mode=='quote':", """r['analysis']=' '+' '.join('word%04d'%i for i in range(1000))+' '
r['finding']=r['finding'].ljust(690,'z')
r['challenge']=r['challenge'].ljust(340,'a')
r['question']=r['question'].ljust(340,'q')
if mode=='quote':"""))
    start(1)
    finish('complete')
    rows=R.status_rows()
    assert (1600 if level=='before' else 4000)==turn_packet.NOTE_LIMIT
    note=rows[-1]['note']
    assert len(note)<=turn_packet.NOTE_LIMIT and 'q'*200 in note
    prompt,data=R.make_packet(ROOT,rows,R.journal_match(lab.book,rows[-1]),'codex',R.BUNDLE,r.d)
    assert data['previous_review']['analysis']==' '.join('word%04d'%i for i in range(1000))
    assert len(prompt.encode())<=230000 and any(not v['context_only'] and k.startswith('F') for k,v in data['files'].items())
elif case=='transient':
    def short(*args):
        raise kit.Unavailable('Waiting for desktop memory headroom')
    kit.preflight=short
    start(1)
    finish('held')
    assert not calls() and R.head()==p['head'] and not ui()['relay']['resolution']
    kit.preflight=lambda:lab.caps
    for stage in (3,4,5):
        kit.execute=short
        start(1)
        finish('held')
        assert R.status_rows()[-1]['state']=='BLOCKED' and not ui()['relay']['resolution']
        assert retry_guard.latest_failure(R.status_rows())[1]['failure_kind']=='unavailable'
        kit.execute=fake_build
        start(1)
        finish('complete')
        assert selected()==stage and len(calls())==2*(stage-2)
elif case=='retry-once':
    mode('failbuild')
    start(1)
    finish('held')
    for attempt in (1,2):
        saved=R.head()
        start(1)
        finish('held')
        assert R.head()==saved and len(calls())==attempt
        req=resolve('retry')
        if attempt==2:mode('pass')
        ui('turn_resolve',req)
        finish('held' if attempt==1 else 'complete')
        reject(lambda:ui('turn_resolve',req))
        assert len(calls())==attempt+1 and r.d['limit']==1 and r.permission is None
    assert selected()==3 and sum(x['label']=='Retry once' for x in lab.book.history(50))==2
elif case=='brief':
    brief=ROOT/turn_packet.BRIEF
    brief.parent.mkdir(exist_ok=True,parents=True)
    brief.write_text('Independent review of the high precision comparison. '*820)
    brief.chmod(0o600)
    for count in (2,1):
        start(count)
        finish('complete')
    seen=[item['cycle'].get('brief_sha256') for item in reversed(r.d['history'])]
    assert seen==[host.sha(brief),host.sha(brief),None],seen
    brief.write_bytes(b'')
    start(1)
    finish('complete')
    assert 'Skipped' in r.d['brief_status'] and len(calls())==4
elif case in ('orphan','two-orphans'):
    # Lose an acknowledgement after committing, then reproduce the old relay
    # advancing past that unresolved row. Never skip reconciliation in production.
    exchange=client.exchange
    recover=R.reconcile.reconcile
    def cut(*args,**kw):
        ack=exchange(*args,**kw)
        if ack.get('journal') is True:raise TimeoutError('lost acknowledgement')
        return ack
    client.exchange=cut
    start(1)
    finish('held')
    stale=R.status_rows()[-1]
    if case=='orphan':
        client.exchange=exchange
        assert post('codex','An independent manual check. Verify the pilot controls on the next build.')['journal']
    else:
        R.reconcile.reconcile=lambda *a:None
        try:
            start(1)
            finish('held')
        finally:
            R.reconcile.reconcile=recover
            client.exchange=exchange
    saved=R.head()
    assert saved!=stale['hash'] and selected()==0
    start(1)
    finish('held')
    req=resolve('supersede')
    assert req['record']==stale['hash']
    log=flow.directory(R.read_claim(stale['prev'])['tag'])/'build.log'
    raw=log.read_bytes()
    log.write_bytes(b'corrupt')
    reject(lambda:ui('turn_resolve',req))
    log.write_bytes(raw)
    ui('turn_resolve',req)
    reject(lambda:ui('turn_resolve',req))
    assert selected()==0 and R.head()==saved and stale['hash'] in R.reconcile.decisions(lab.book,R.status_rows())[0]
    start(1)
    finish('complete')
    assert (selected(),len(calls()))==((3,2) if case=='orphan' else (4,3))
elif case in ('retire','retire12','retire13','retire15'):
    version=kit.version
    recipes={'retire':R.reconcile.OLD_RECIPE,'retire12':R.reconcile.RECIPE_12,'retire13':R.reconcile.RECIPE_13,'retire15':R.reconcile.RECIPE_133}
    kit.version=lambda:recipes[case]
    start(1)
    finish('complete')
    old=flow.read_current()
    saved=flow.CURRENT.read_bytes()
    kit.version=version
    start(1)
    finish('held')
    req=resolve('retire')
    ui('turn_resolve',req)
    assert selected()==0 and len(calls())==1 and R.head()==old['ledger']
    assert (flow.ROOT/('retired-'+old['id']+'.json')).read_bytes()==saved
    start(1)
    finish('complete')
    assert selected()==3 and len(calls())==2
elif case=='legacy':
    prev=R.status_rows()[-1]
    tag='claude-'+prev['hash'][:10]+'-0123456789'
    folder=flow.directory(tag)
    folder.mkdir(parents=True)
    source=R.journal_match(lab.book,prev)
    answer='Independent review of a diagnostic build. Check its recipe on the next turn.'
    fields=dict(case='IDENTITY',finding=answer,challenge=answer,analysis=answer,question=answer,state='REPORTED',sources=[])
    raw=turn_packet.pack(dict(format='foundry-turn-1',actor='claude',bundle=R.BUNDLE,result=fields,
                              input_ledger=prev['hash'],input_journal=source['n'],verified_excerpts=[],
                              run=dict(id=tag,model='fixture',input_event_chain=source['chain'])))
    (folder/'response.json').write_text(turn_packet.pack(fields))
    (folder/'receipt.json').write_text('altered')
    R.claim(prev['hash'],tag,'recording')
    assert client.exchange('note',action='record',actor='claude',case='IDENTITY',state='REPORTED',
                           expected_head=prev['hash'],text=answer,receipt=raw)['journal']
    start(1)
    finish('held')
    assert not calls() and R.read_claim(prev['hash'])['phase']=='recording'
    (folder/'receipt.json').write_text(raw)
    start(1)
    finish('complete')
    assert R.read_claim(prev['hash'])['phase']=='recorded' and selected()==3 and len(calls())==1
else:raise AssertionError('unknown case')
assert not lab.book.jobs(True)
lab.book.verify()
print('PASS peer review fixture',case,level,flush=True)
