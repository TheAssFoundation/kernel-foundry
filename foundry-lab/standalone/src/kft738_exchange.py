"""Local Foundry Lab 1.0 adapter for the KFT-738 tracker. One isolated invocation per operation."""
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
VERSION='KFT-738 exchange 1.0'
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
    import mirror
    moved=Path.home()/'projects/Kernel-foundry/KernelFoundryTesting'
    if moved.is_dir():
        need(not os.path.lexists(mirror.OWNER) and moved.resolve()==moved,'Ambiguous owner mirror')
        checked(moved/'baseline.json',BASEHASH)
        mirror.OWNER=moved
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
def string(v,limit,label):
    need(isinstance(v,str) and 0<len(v)<=limit and v.strip() and '\x00' not in v and len(v.encode())<=limit*4,'Invalid '+label)
    return v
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
    allowed={'actor','text','action'}
    if action=='note':
        need(set(args)<=allowed|{'job'},'Ordinary notes do not accept file or ledger fields')
        return request('note',args={k:v for k,v in args.items() if k!='action'})
    need(set(args)<=allowed|({'filename'} if action=='write' else {'case','state','expected_head','receipt','evidence'}),'Unexpected action fields')
    text=string(args.get('text'),32768 if action=='write' else 1600,'text')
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
        # Same lock and append implementation as track.record. Never emulate or edit a ledger row.
        # Run the one-way mirror separately so a failed copy cannot look like a failed append.
        import mirror
        mirror_fn=mirror.sync
        try:
            mirror.sync=lambda:None
            t.add(rows,case,state,LABELS[actor],text,[rel,*labels])
        except TimeoutError:raise
        except Exception as e:raise RuntimeError('Check ledger and journal before any retry. '+str(e)[:155]) from e
        finally:mirror.sync=mirror_fn
        after=t.rows_checked()
        row=after[-1]
        need(row==rows[-1] and row['artifacts'][0]['sha256']==meta['sha256'],'Ledger readback changed')
        result=summary(t,after,kind='record',receipt=meta,case=case,state=state,saved=True,journal=False,mirror='pending')
        result['mirror']=owner_copy(t)
        result['receipt_mirror']=mirror_file(t,rel)
        # A pause after the durable append must not bypass the controller or silently replay a note.
        msg=f"KFT738 #{row['seq']} {row['hash']} | {case} {state} | HOLD\n{text}"
        try:
            need(not os.path.lexists(STORE/'paused'),'Paused after ledger commit')
            ack=request('note',args={'actor':actor,'text':msg})
            need(ack.get('saved') and re.fullmatch(SHA,ack.get('chain','')),'Missing controller acknowledgement')
            events=request('status',args={})['events']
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
        v=orig(op,**kw)
        if op=='status':
            try:
                guard(v)
                v['ledger']=inspect_ledger()
            except TimeoutError:raise
            except Exception as e:
                v['ledger']=dict(adapter=VERSION,verified=False,promotion='HOLD',error=str(e)[:260])
        return v
    b.request=handle
    for d in b.LAB:
        if d['name']=='status':
            d['description']='Get queue, pause state, latest journal and a live track.py verify result in ledger. Check verified, head and snapshot before work. No job started.'
        if d['name']=='note':
            d['description']='Post a journal note (default), write a versioned text file in lab inbox/shared, or append tracker work + journal. write needs filename and text. record needs case, state, expected_head from status.ledger, receipt, text and optional evidence. Check journal separately after interruption. No shell.'
            p=d['inputSchema']['properties']
            p.update(action=b.choices(*ACTIONS),filename=dict(type='string',maxLength=96),
                     case=dict(type='string',maxLength=64),state=b.choices(*STATES),
                     expected_head=dict(type='string',pattern='^[0-9a-f]{64}$'),
                     receipt=dict(type='string',maxLength=32768),evidence=dict(type='array',items=dict(type='string'),maxItems=8))
            p['text']=dict(type='string',maxLength=32768)
if __name__=='__main__':
    os.umask(0o077);sys.dont_write_bytecode=True
    try:
        need(len(sys.argv)==2 and sys.argv[1] in ('status','note','coverage','evidence','review','submit','verify-ledger'),'Unknown verb')
        b=core();bind(b)
        raw=sys.stdin.buffer.read(262145);need(len(raw)<=262144,'Oversized request')
        args=json.loads(raw);need(type(args)==dict,'Invalid arguments')
        if sys.argv[1]=='verify-ledger':
            need(not args,'Unexpected ledger arguments')
            result=inspect_ledger()
        else:result=b.local(sys.argv[1],args)
        print(json.dumps(dict(result=result),allow_nan=False))
    except Exception as e:
        print(json.dumps(dict(error=type(e).__name__+' during local exchange. Check pause, ledger and journal before retrying.')))
        sys.exit(1)
