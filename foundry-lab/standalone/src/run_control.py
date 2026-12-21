"""Controller-only checks over the two native builds. No model-supplied paths or commands."""
import json,re,inventory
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

def queue(c,rows,extra=False):
    done=set()
    for row in rows[c['row']:]:
        doc=ledger_receipt(STORE/'KernelFoundryTesting',row)
        if doc and row['state']=='REPORTED':
            audit=doc.get('cycle',{})
            if audit.get('previous')==c['id'] and audit.get('status')=='reviewed' and audit.get('check'):
                done.add(audit['check']['id'])
    pending=[]
    for check,question in (QUESTIONS | (EXTRA if extra else {})).items():
        for name in HELPERS:
            key=digest(pack([c['id'],c['result']['manifest'],name,check,question]).encode())
            if key not in done:
                pending.append(dict(id=key,target=name,check=check,question=question,requires=c['id'],evidence=c['result']['manifest']))
    return pending

def inspect(root,item):
    name=item['target']; kind=item['check']
    need(name in HELPERS and kind in (QUESTIONS | EXTRA),'Unknown audit')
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

        audit=doc['cycle']
        need((audit['previous'] or state['initial_build'])==v['previous'],'Prior selection mismatch')
        if v['status']=='reviewed':
            check=audit.get('check',{})
            need(check.get('requires')==v['build'] and audit['action']=='finish','Unverified review')
        else:
            import cycle
            selected=dict(tag=v['tag'],row=row['seq'],ledger=row['hash'],receipt=row['artifacts'][0]['source'],batch=state['batch'],
                          at=v['at'],promotion='HOLD',edits=audit['edits'],result=audit['result'])
            need(cycle.kit.hashval(selected)==v['build'],'Unbound build successor')

def metrics(c):
    linked=set(c['result']['linked'] if c else ()) & set(HELPERS)
    return dict(pilot=dict(n=len(linked),d=5,percent=20*len(linked)),configured=inventory.summary(c,set(c['result']['linked']) if c else set()))
