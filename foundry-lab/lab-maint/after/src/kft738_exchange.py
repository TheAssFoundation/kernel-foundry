"""Local Foundry Lab 1.0 adapter for the KFT-738 tracker. Loaded in the existing stdio bridge."""
import os, sys, stat, hashlib, types, io, contextlib, json, re, shutil, time
from pathlib import Path
APP=Path.home()/'.local/share/foundry-lab'
STORE=Path.home()/'.local/state/foundry-lab'
ROOT=STORE/'KernelFoundryTesting'
BUNDLE='636db359b2c64ccaa62daea6b2b379c321505f35637ac62d5c284ee240c8b635'
BASEHASH='0cc09de0cf22591c3452f63832e3351d57bffd44cd9ec21c719451a9ff143b7c'
PIN={'bridge.py':'f8de969f4617627b9a06dab6fb2e6930806fa387d63178da2ca4da073e8411eb',
     'host.py':'eefb63b3b85a68a1ea45357e9d0670dc4041c10b011ce11ce146be630fc554e1',
     'owner.py':'579ecca2089e3c0dfcf6cc9f8a1cf77ba538f8260fa5e9fc863ba2d5d58b21f9',
     'journal.py':'9ce5ab7024113d80e5ce37cd806afd134639c10c62bc403f3b8a447176b3fbfe'}
ACTIONS=('note','write','record')
STATES=('OPEN','RUNNING','REPORTED','BLOCKED','FAILED','DONE')
LABELS={'codex':'Codex','claude':'Claude'}
SHA='[a-f0-9]{64}'
VERSION='KFT-738 exchange 2.0.0'
def need(ok,message):
    if not ok:raise ValueError(message)
def sha(b):return hashlib.sha256(b).hexdigest()
def checkfile(p):
    need(p.resolve()==p and p.is_file() and p.stat().st_nlink==1,'Missing, linked or redirected file '+str(p))
def checked(p,h):
    checkfile(p);raw=p.read_bytes()
    need(sha(raw)==h,'Pinned file differs '+p.name)
    return raw
def module(name,p,h):
    # Fixed reviewed modules only. No imports from agent-created files, user site or stale bytecode.
    raw=checked(p,h)
    if name=='track':
        # The installed baseline and CLI stay byte-identical. Only this adapter's writer changes.
        need(sha(raw)=='8cdb82954b03cfc66213c8cef9907df2f8c03995d7663089a8f81261914be320','Unknown tracker version')
        raw=raw.replace(b'0<len(note.strip())<=1600',b'0<len(note.strip()) and len(note)<=4000')
        need(sha(raw)=='b3d96eeaa538866f604683de0afa6fdeb8f1cf718a459f11403b089c18ab8255','Unexpected adapter tracker version')
    m=types.ModuleType(name);m.__file__=str(p);sys.modules[name]=m
    exec(compile(raw,str(p),'exec'),m.__dict__)
    return m
def core(owner=False):
    for name in (['host','bridge','journal','owner'] if owner else ['host','bridge']):
        module(name,APP/'src'/(name+'.py'),PIN[name+'.py'])
    import bridge
    return bridge
def tracker():
    need(ROOT.is_dir() and ROOT.resolve()==ROOT,'Unexpected lab root')
    base=json.loads(checked(ROOT/'baseline.json',BASEHASH))
    checked(ROOT/'plan.json',base['plan.json'])
    for name in ('check','track','mirror'):
        k='tools/'+name+'.py'
        module(name,ROOT/k,base[k])
    import track as t
    need(t.P==ROOT,'Tracker root differs')
    return t
def guard(s,write=False):
    need(not os.path.lexists(STORE/'paused') and s['phase']=='open' and not s['guard'] and not s['engine'] and not s['error'],'Lab paused, Unreal active or controller unavailable')
    need(s['bundle']==BUNDLE and s['coverage']['promotion']=='HOLD','Wrong diagnostic bundle or promotion state')
    need(0<=s['now']-s['heartbeat']<=6,'Monitor heartbeat stale')
    r=s['resources']
    need(0<r['cpus']<=r['hostcpus']//2 and 0<r['ram']<=r['hostram']//2,'Unexpected resource budget')
    if write:
        need(shutil.disk_usage(STORE).free>32*1024**2,'Keep 32 MiB for ledger metadata')
        need(not os.path.lexists(STORE/'paused'),'Lab paused')
def inspect_ledger():
    """Invoke the exact installed track.py verify entry point. Capture the rows under its own lock."""
    t=tracker()
    saved=sys.argv
    checked_rows=t.rows_checked
    snapshot=[]
    def capture(*a,**kw):
        rows=checked_rows(*a,**kw)
        snapshot.extend(rows)
        return rows
    out=io.StringIO()
    try:
        t.rows_checked=capture
        sys.argv=[t.__file__,'verify']
        with contextlib.redirect_stdout(out):t.main()
    finally:
        sys.argv=saved
        t.rows_checked=checked_rows
    return summary(t,snapshot,stdout=out.getvalue().strip(),
                   workspace='inbox/shared', note_actions={'write':['actor','filename','text'],
                   'record':['actor','case','state','expected_head','receipt','text','evidence (optional)']})
def summary(t,rows,**extra):
    latest=t.latest(rows)
    return dict(adapter=VERSION,verified=True,entries=len(rows),head=rows[-1]['hash'],snapshot=t.anchor(rows),
                reviews=len(t.reviews(rows)),closed=t.closed(rows),done=sum(x['state']=='DONE' for x in latest.values()),
                total=len(t.CASES),promotion='HOLD',root=str(ROOT),**extra)
LIMITS={'note':4000,'record':4000,'write':32768,'review':1800}
def string(v,limit,label):
    need(isinstance(v,str),label+' must be text. Nothing was written.')
    size=len(v)
    message=f'{label} length {size} Unicode characters, limit {limit}. Nothing was written.'
    need(0<size<=limit,message)
    need(v.strip() and '\x00' not in v and not re.search(r'[\ud800-\udfff]',v),'Use nonblank Unicode without NUL or unpaired surrogates. '+message)
    return v
def verify_input(a,action):
    string(a.get('text'),LIMITS[action],'text')
    if action=='record':
        for key,lim in [('receipt',32768),('case',64),('expected_head',64)]:
            string(a.get(key),lim,key)
        need(re.fullmatch(SHA,a['expected_head']),'expected_head requires 64 lowercase hex characters. Nothing was written.')
        extra=a.get('evidence',[])
        need(type(extra)==list,'evidence requires an array. Nothing was written.')
        need(len(extra)<=8,f'evidence length {len(extra)} paths, limit 8. Nothing was written.')
        for i,path in enumerate(extra):string(path,320,f'evidence[{i}]')
    if action=='write':string(a.get('filename'),96,'filename')
    if 'job' in a:
        job=string(a['job'],12,'job')
        need(re.fullmatch('[0-9a-f]{12}',job),'job requires 12 lowercase hex characters. Nothing was written.')
def contract(b,d):
    p=d['inputSchema']['properties']
    if d['name']=='status':
        d['description']='Status and ledger verification with four newest event previews (first 300 Unicode characters). Pass first=N for full event N, or first=N,last=M for up to eight inclusive, chain-verified events in ascending order. Hash the sorted compact UTF-8 body without n and chain, prefixed by previous_chain and a newline.'
        p.update(first=dict(type='integer',minimum=1),last=dict(type='integer',minimum=1))
        d['inputSchema']['dependencies']={'last':['first']}
    if d['name']=='review':
        d['description']+=' Review text limit 1800 Unicode characters. Job ID is 12 lowercase hex characters.'
        p['text']=dict(type='string',minLength=1,maxLength=1800)
    if d['name']=='note':
        d['description']=('Lengths count Unicode code points, including whitespace. note (default) text 1–4000, optional job ID 12 lower hex. '
            'write text 1–32768 and filename 1–96. record text 1–4000 excluding the generated header, receipt 1–32768, case 1–64, state and expected_head (64 lower hex). '
            'Optional evidence up to 8 unique relative paths of 1–320 each and 4194304 bytes combined. Nonblank text only, no NUL. '
            'Check status before a record. After an interrupted acknowledgement verify the head and full event before any retry.')
        p.update(action=b.choices(*ACTIONS),filename=dict(type='string',minLength=1,maxLength=96,pattern='^[A-Za-z0-9][A-Za-z0-9_.+-]{0,95}$'),
                 case=dict(type='string',minLength=1,maxLength=64),state=b.choices(*STATES),
                 expected_head=dict(type='string',pattern='^[0-9a-f]{64}$'),
                 receipt=dict(type='string',minLength=1,maxLength=32768),evidence=dict(type='array',items=dict(type='string',minLength=1,maxLength=320),maxItems=8,uniqueItems=True))
        p['text']=dict(type='string',minLength=1,maxLength=32768)
        # Keep the root object shape for MCP. Branches narrow allowed fields and text.
        def branch(action,required,optional):
            keys=('actor','text','action',*required,*optional)
            sub={k:p[k] for k in keys}
            sub.update(action={'enum':[action]},text=dict(type='string',minLength=1,maxLength=LIMITS[action]))
            return dict(required=[*required]+([] if action=='note' else ['action']),properties=sub,additionalProperties=False)
        d['inputSchema']['oneOf']=[branch('note',[],['job']),branch('write',['filename'],[]),
            branch('record',['case','state','expected_head','receipt'],['evidence'])]
def immutable(t,name,raw):
    dst=t.safe(Path(name))
    if dst.exists():checkfile(dst)
    t.newfile(name,raw)
    return dict(path=name,sha256=sha(raw),bytes=len(raw))
def local_checks(t):
    for f in ('ledger.jsonl','ledger.head','README.md'):
        checkfile(ROOT/f)
    for f in ('.documents-index','.kf738-install.json','.ledger.lock'):
        if os.path.lexists(ROOT/f):checkfile(ROOT/f)
def extra_evidence(t,paths):
    need(type(paths)==list and len(paths)<=8 and all(type(p)==str for p in paths) and len(set(paths))==len(paths),'Use up to eight distinct receipt paths')
    total=0
    for name in paths:
        need(len(name)<=320 and re.fullmatch(r'(?:inbox|records|vault)/(?:[A-Za-z0-9][A-Za-z0-9_.+-]*/)*[A-Za-z0-9][A-Za-z0-9_.+-]*',name),'Use a relative lab evidence path')
        p=t.safe(Path(name));checkfile(p);total+=p.stat().st_size
        need(p.stat().st_size>0 and total<=4194304,'Empty evidence or >4 MiB total')
    return paths
def mirror_file(t,rel,ref=None):
    # Only immutable work versions with a server-generated path. Never replace an owner's edits.
    import mirror
    if not (ROOT/'.kf738-install.json').is_file():return 'inactive'
    try:
        need(len(rel)<=320 and re.fullmatch(r'inbox/(?:[A-Za-z0-9][A-Za-z0-9_.+-]*/)*[A-Za-z0-9][A-Za-z0-9_.+-]*',rel),'Unknown version')
        if ref is not None:
            need(ref['source']==rel and ref['path']=='vault/'+ref['sha256'],'Unexpected archive mapping')
            src=t.safe(Path(ref['path']));expected=ref['sha256']
        else:
            need(re.fullmatch(r'inbox/shared/(claude|codex)/[a-f0-9]{64}/[A-Za-z0-9][A-Za-z0-9_.+-]{0,95}',rel),'Unknown version')
            src=t.safe(Path(rel));expected=src.parent.name
        checkfile(src)
        raw=src.read_bytes();need(sha(raw)==expected,'Version differs')
        dst=mirror.OWNER/rel
        for path in reversed([p for p in dst.parents if p != Path.home() and Path.home() in p.parents]):
            mirror.directory(path)
        if os.path.lexists(dst):
            checkfile(dst)
            return 'synced' if dst.read_bytes()==raw else 'owner edits preserved'
        import tempfile
        with tempfile.NamedTemporaryFile(dir=dst.parent,delete=False) as out:
            out.write(raw);out.flush();os.fsync(out.fileno())
        try:os.link(out.name,dst);t.fsdir(dst.parent)
        finally:Path(out.name).unlink(missing_ok=True)
        return 'synced'
    except TimeoutError:raise
    except Exception as e:return 'pending · '+str(e)[:120]
def catchup():
    t=tracker()
    with t.lock():
        rows=t.rows_checked()
        need(not os.path.lexists(STORE/'paused'),'Lab paused before sync')
        status=owner_copy(t)
        refs=[a for row in rows for a in row['artifacts'] if a.get('source','').startswith('inbox/') and a['path'].startswith('vault/')]
        copied=0;skips=[]
        for a in refs:
            need(not os.path.lexists(STORE/'paused'),'Lab paused during sync. Existing copies preserved.')
            result=mirror_file(t,a['source'],a)
            if result=='synced':copied+=1
            else:skips.append(a['source']+' · '+result)
        print('Documents mirror',status,'·',copied,'of',len(refs),'named receipts match')
        for msg in skips[:6]:print('Preserved or pending',msg)
def owner_copy(t):
    # Keep the stock one-way export policy. No client can choose a Documents path.
    # Ledger commits are acknowledged independently of a later mirror conflict.
    import mirror
    if not (ROOT/'.kf738-install.json').is_file():return 'inactive'
    try:
        return 'synced' if mirror.sync() else 'owner edits preserved'
    except TimeoutError:raise
    except Exception as e:return 'pending, owner copy unchanged or incomplete · '+str(e)[:140]
def operate(args,request):
    action=args.get('action','note')
    need(isinstance(action,str) and action in ACTIONS,'Invalid action')
    actor=args['actor'];need(actor in LABELS,'Use codex or claude')
    verify_input(args,action)
    allowed={'actor','text','action'}
    if action=='note':
        need(set(args)<=allowed|{'job'},'Ordinary notes do not accept file or ledger fields')
        return request('note',args={k:v for k,v in args.items() if k!='action'})
    need(set(args)<=allowed|({'filename'} if action=='write' else {'case','state','expected_head','receipt','evidence'}),'Unexpected action fields')
    text=args['text']
    guard(request('status',args={}),True)
    t=tracker()
    local_checks(t)
    with t.lock():
        rows=t.rows_checked()
        need(not t.closed(rows),'Handoff already archived')
        if action=='write':
            name=string(args.get('filename'),96,'filename')
            need(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.+-]{0,95}',name),'Use a simple filename without directories')
            raw=text.encode()
            path='inbox/shared/'+actor+'/'+sha(raw)+'/'+name
            need(not os.path.lexists(STORE/'paused'),'Paused before saving')
            meta=immutable(t,path,raw)
            return dict(saved=True,kind='workspace',journal=False,ledger=False,mirror=mirror_file(t,path),**meta)
        case=args.get('case');state=args.get('state')
        need(type(case)==str and case in t.CASES and case!='BASE' and state in STATES,'Use a real work case and state, excluding BASE')
        need(args.get('expected_head')==rows[-1]['hash'],'Ledger head moved. Check lab.status and ledger.jsonl before recording. No append.')
        if state=='DONE':
            need(case not in ('SCAN','PRIOR','ORIGINAL','LIVE') and not case.startswith(('BOOT-','KVM-')),'Use the dedicated collector')
            need(args.get('evidence'),'DONE needs independently readable supporting evidence')
            need(all(t.latest(rows).get(x,{}).get('state')=='DONE' for x in t.CASES[case].get('after',[])),'Missing prerequisite')
        labels=extra_evidence(t,args.get('evidence',[]))
        raw=string(args.get('receipt'),32768,'receipt').encode()
        need(raw.strip()!=text.encode().strip(),'Give a distinct evidence receipt')
        rel='inbox/shared/'+actor+'/'+sha(raw)+'/receipt.txt'
        need(rel not in labels,'Duplicate receipt')
        need(not os.path.lexists(STORE/'paused'),'Paused before saving')
        meta=immutable(t,rel,raw)
        rules=(VERSION+' | Unicode code points | note=4000 record=4000 write=32768 receipt=32768 | preview=4x300 | status(first,last) inclusive up to 8\n').encode()
        rules_id='inbox/shared/'+actor+'/'+sha(rules)+'/adapter.txt'
        immutable(t,rules_id,rules)
        # Same lock and append implementation as track.record. Never emulate or edit a ledger row.
        # Run the one-way mirror separately so a failed copy cannot look like a failed append.
        import mirror
        mirror_fn=mirror.sync
        try:
            mirror.sync=lambda:None
            t.add(rows,case,state,LABELS[actor],text,[rel,*labels]+([] if rules_id in labels or rules_id==rel else [rules_id]))
        except TimeoutError:raise
        except Exception as e:raise RuntimeError('Check ledger and journal before any retry. '+str(e)[:155]) from e
        finally:mirror.sync=mirror_fn
        after=t.rows_checked()
        row=after[-1]
        need(row==rows[-1] and row['artifacts'][0]['sha256']==meta['sha256'],'Ledger readback changed')
        result=summary(t,after,kind='record',receipt=meta,case=case,state=state,saved=True,journal=False,mirror='pending')
        result['mirror']=owner_copy(t)
        result['receipt_mirror']=mirror_file(t,rel)
        result['adapter_mirror']=mirror_file(t,rules_id)
        result['evidence_mirror']={a['source']:mirror_file(t,a['source'],a) for a in row['artifacts']
                                   if a['source'] in labels and a['source'].startswith('inbox/shared/') and
                                   a['path'].startswith('vault/')}
        # A pause after the durable append must not bypass the controller or silently replay a note.
        msg=f"KFT738 #{row['seq']} {row['hash']} | {case} {state} | HOLD\n{text}"
        try:
            need(not os.path.lexists(STORE/'paused'),'Paused after ledger commit')
            ack=request('note',args={'actor':actor,'text':text,'record_header':msg[:-len(text)]})
            need(ack.get('saved') and re.fullmatch(SHA,ack.get('chain','')),'Missing controller acknowledgement')
            events=request('status',args={'first':ack['event']})['events']
            entry=next((e for e in events if e.get('chain')==ack['chain']),None)
            need(entry and entry.get('actor')==actor and entry.get('label')=='Note' and entry.get('text')==msg,'Missing journal readback')
            result.update(chain=ack['chain'],journal=True,event=entry['n'])
        except TimeoutError:raise
        except Exception as e:result.update(journal='unconfirmed',warning='Ledger committed. Check latest journal before posting just the missing note. Do not repeat the record. '+str(e)[:110])
        return result
def bind(b):
    orig=b.request
    def handle(op,**kw):
        if op=='note':return operate(kw.get('args',{}),orig)
        if op=='review':verify_input(kw.get('args',{}),'review')
        v=orig(op,**kw)
        if op=='status' and not kw.get('args'):
            try:
                guard(v)
                v['ledger']=inspect_ledger()
            except TimeoutError:raise
            except Exception as e:
                v['ledger']=dict(adapter=VERSION,verified=False,promotion='HOLD',error=str(e)[:260])
        return v
    b.request=handle
    for d in b.LAB:contract(b,d)
if __name__=='__main__':
    os.umask(0o077);sys.dont_write_bytecode=True
    need(sys.argv[1:]==['lab'],'Only lab mode is supported')
    b=core()
    bind(b)
    b.main()
