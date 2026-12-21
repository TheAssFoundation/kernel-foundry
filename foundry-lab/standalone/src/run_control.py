"""Controller-only checks over the two native builds. No model-supplied paths or commands."""
import json,re,inventory,expansion
from functools import lru_cache
from host import STORE, atomic, sha
from turn_packet import need, pack, digest, ledger_receipt

HELPERS=('int_pow','int_sqrt','num_digits','crc16','crc7_be')
QUESTIONS={
 'executable':'Does the ELF executable segment contain the verified linked function bytes at the recorded address?',
 'readers':'Do the independent Rust and Python object readers agree on the corrected function?',
 'dependencies':'Are all corrected relocations in the function and limited to the return thunk?',
 'repeat':'Does the second corrected link reproduce the address, size and linked code?',
 'parity':'Do the parity readers agree and does the parity function reproduce across trials?',
}

EXTRA={'parity-dependencies':'Are parity relocations bounded and free of calls beyond the return thunk?'}

def sweep_stamp():
    try:return (STORE/'sweeps/current.json').stat().st_mtime_ns
    except FileNotFoundError:return 0

@lru_cache(maxsize=2)
def review_index(folder,seal,stamp,selection,series):
    # Discovery only. Reopen and verify the raw evidence at both dispatch and commit.
    import sweep
    p=sweep.read(folder/'plan.json')
    if p['series']!=series or p['selection']!=selection:return p,[]
    need(sweep.key(p)==seal,'Sweep plan changed')
    items=[];seen=set()
    for n,case in enumerate(p['cases']):
        a=sweep.read(folder/f'{n}.json')
        if a['state']!='verified':continue
        need(a['tag'] not in seen and a['plan']==seal and a['case']==case and a['step']==n+1,'Duplicate or mismatched sweep result')
        seen.add(a['tag'])
        items.append(review_item(p,n,a,folder.name))
    return p,items

def review_item(p,n,a,run):
    case=p['cases'][n];spec=p['builds'][case['identity']];slot=case['slot']
    scope='selected' if spec['build']==p['selection'] else 'historical'
    target=f"{scope} {spec['build'][:12]} · {case['suite']} #{n+1}"
    question=f"Does the {slot['arm']} serial record confirm {slot['rounds']} rounds, expected width and clean completion?"
    proof=digest(pack(a).encode())
    return dict(id=digest(pack(['serial',a['tag'],a['sha256']]).encode()),target=target,check='serial',question=question,
                requires=p['selection'],evidence=proof,sweep=run,step=n+1)

def reviews(c,rows):
    import sweep,cycle,checks
    if not sweep_stamp():return []
    status=sweep.read(STORE/'sweeps/current.json');run=status['id']
    if not status.get('total') or status['state'] not in ('complete','incomplete','failed') or status['finished']!=status['total']:return []
    need(re.fullmatch('[a-f0-9]{12}',run),'Invalid sweep ID')
    folder=STORE/'sweeps'/run
    p,items=review_index(folder,status['digest'],sweep_stamp(),c['id'],cycle.series_id())
    if not items or p['contract']!=checks.CONTRACT:return []
    need(p['head'] in {r['hash'] for r in rows} and len(p['cases'])==status['total'],'Sweep outside ledger')
    spec,=[b for b in p['builds'].values() if b['build']==c['id']]
    need(all(spec[k]==c['result'][k] for k in ('images','config','manifest')),'Sweep selection changed')
    return sorted(items,key=lambda v:v['target'].startswith('historical'))

def serial(item):
    import sweep
    run=item['sweep'];n=item['step']-1
    need(re.fullmatch('[a-f0-9]{12}',run) and type(n)==int and n>=0,'Invalid serial assignment')
    folder=STORE/'sweeps'/run
    p=sweep.read(folder/'plan.json');a=sweep.read(folder/f'{n}.json')
    need(a['state']=='verified' and item==review_item(p,n,a,run),'Serial receipt changed')
    sweep.verify_result(p,n,a,set())
    return dict(result=a['result'],probe_names=[v['name'] for v in a['probes']],serial_sha256=a['sha256'])

def queue(c,rows,extra=True):
    done=set()
    for row in rows[c['row']:]:
        doc=ledger_receipt(STORE/'KernelFoundryTesting',row)
        if doc and row['state']=='REPORTED':
            audit=doc.get('cycle',{})
            if audit.get('previous')==c['id'] and audit.get('status')=='reviewed' and audit.get('check'):
                done.add(audit['check']['id'])
    pending=[]
    for check,question in (QUESTIONS | (EXTRA if extra else {})).items():
        for name in HELPERS+tuple(x for x in expansion.TARGETS if x in c['result']['linked']):
            key=digest(pack([c['id'],c['result']['manifest'],name,check,question]).encode())
            if key not in done:
                pending.append(dict(id=key,target=name,check=check,question=question,requires=c['id'],evidence=c['result']['manifest']))
    pending.extend(v for v in reviews(c,rows) if v['id'] not in done)
    return pending

def inspect(root,item):
    name=item['target']; kind=item['check']
    if kind=='serial':return dict(**item,observed=serial(item))
    need(name in HELPERS+expansion.TARGETS and kind in (QUESTIONS | EXTRA),'Unknown audit')
    stem='foundry_'+('math' if name in HELPERS[:3] else name)+'.o'
    def read(trial,reader):
        p=root/str(trial)/('candidate' if kind.startswith('parity') else 'corrected')/stem
        f=p.with_name(stem+'.'+reader+'.json')
        need(f.resolve()==f and p.resolve()==p and f.stat().st_size<1048576,'Unexpected object receipt')
        doc=json.loads(f.read_text())
        need(sha(p)==doc['object_sha256'] and name in doc['exports'],'Object or export mismatch')
        fn,=[v for v in doc['functions'] if v['name']==name]
        return fn
    if kind=='executable':
        from checks import linked_body
        return dict(**item,observed=linked_body(root,name))
    first=read(1,'objcheck')
    if kind in ('readers','parity'):need(first==read(1,'audit'),'Readers disagree')
    if kind in ('repeat','parity'):need(first==read(2,'objcheck'),'Non-reproducible function')
    if kind.endswith('dependencies'):
        need(all(0<=off<=first['size']-4 and typ in ('R_X86_64_PLT32','R_X86_64_PC32') and
                 re.fullmatch('__x86_return_thunk-0x0*4',sym) for off,typ,sym in first['relocations']),'Review relocation dependencies')
    return dict(**item,observed=first)

def plan(args):
    size=args['limit']; repeats=args.get('batches',1); qualify=args.get('qualify',size==16)
    need(type(size)==int and size in (0,1,2,4,8,16),'Unexpected turn budget')
    need(type(repeats)==int and 1<=repeats<=16 and type(qualify)==bool,'Invalid batch options')
    need(size or (repeats==1 and not qualify),'Continuous mode already has checkpoints')
    return dict(batch_size=size,batches=repeats,qualify=qualify,limit=size*repeats)

def automatic(d):
    n=d.get('limit');size=d.get('batch_size',n);repeats=d.get('batches',1)
    return (type(n)==int and type(size)==int and size in (1,2,4,8,16) and type(repeats)==int
            and 1<=repeats<=16 and n==size*repeats and d.get('qualify',n==16) is True)

def eligible(state,c,series,stopped=False):
    history=state.get('verified',[])
    if not (c and not stopped and state.get('active') and state.get('count')==len(history)>0 and ((automatic(state) and state['limit']==len(history)) or (state.get('limit')==0 and (state.get('checkpoint') or {}).get('end')==len(history)))
            and state.get('series')==series and state.get('batch') and c['result']['stage']>=5):return False
    selected=state['initial_build']; seen=set()
    if state['head']!=history[-1]['head']:return False
    rollbacks={q['at']:q for q in state.get('rollbacks',[])}
    for i,v in enumerate(history):
        if i in rollbacks:
            q=rollbacks[i]
            if q['batch']!=state['batch'] or q['series']!=series or q['failed']!=selected or q['head']!=history[i-1]['head']:return False
            selected=q['base']
        if v['previous']!=selected or v['id'] in seen or v['status'] not in ('linked','reviewed'):return False
        if v['status']=='linked':selected=v['build']
        elif selected!=v['build']:return False
        seen.add(v['id'])
    return selected==c['id'] and (selected==state['initial_build'] or c['batch']==state['batch']) and len({v['head'] for v in history})==len(history)

def verify_batch(state,c,rows,series):
    need(eligible(state,c,series),'Incomplete, stale or duplicate batch')
    history=state['verified']
    for row,v in zip(rows[-len(history):],history,strict=True):
        need(row['hash']==v['head'] and row['state']=='REPORTED','Ledger changed during batch')
        doc=ledger_receipt(STORE/'KernelFoundryTesting',row)
        need(doc and doc['run']['id']==v['tag'] and doc['run']['batch']==state['batch'] and doc['run']['series']==series and
             doc['cycle']['status']==v['status'] and doc['cycle'].get('check',{}).get('id',row['hash'])==v['id'], 'Batch proof mismatch')

        actor=row['actor'].lower()
        need(actor==doc['actor']==v['actor'],'Batch actor mismatch')
        if actor=='codex':
            import cycle,turn_worker
            run=doc['run']
            need(run['requested']==v['requested']==(state['models']['codex'] or 'CLI default') and
                 run['reported']==v['reported'],'Batch Codex model mismatch')
            turn_worker.verify_codex(cycle.directory(v['tag']),run)
        audit=doc['cycle']
        need((audit['previous'] or state['initial_build'])==v['previous'],'Prior selection mismatch')
        if v['status']=='reviewed':
            check=audit.get('check',{})
            if check.get('check')=='serial':need(serial(check)==audit['observation'],'Changed serial review')
            need(check.get('requires')==v['build'] and audit['action']=='finish','Unverified review')
        else:
            import cycle
            selected=dict(tag=v['tag'],row=row['seq'],ledger=row['hash'],receipt=row['artifacts'][0]['source'],batch=state['batch'],
                          at=v['at'],promotion='HOLD',edits=audit['edits'],result=audit['result'])
            need(cycle.kit.hashval(selected)==v['build'],'Unbound build successor')

def metrics(c):
    linked=set(c['result']['linked'] if c else ()) & set(HELPERS)
    return dict(pilot=dict(n=len(linked),d=5,percent=20*len(linked)),configured=inventory.summary(c,set(c['result']['linked']) if c else set()))
