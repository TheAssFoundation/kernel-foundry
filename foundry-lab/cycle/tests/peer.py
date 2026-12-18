"""Run inside integration.py's temporary controller and fixture account only."""
import retry_guard
import turn_packet
assert host.HOME==H and H.name.startswith('offline-foundry-')
case=sys.argv[sys.argv.index('--peer')+1]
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
if case=='v1':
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
    assert selected()==3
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
else:raise AssertionError('unknown case')
assert not lab.book.jobs(True)
lab.book.verify()
print('PASS peer review fixture',case,level,flush=True)
