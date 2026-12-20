"""Controller-only checks over the two native builds. No model-supplied paths or commands."""
import json,re,inventory
from host import STORE, atomic, sha
from turn_packet import need, pack, digest, ledger_receipt

HELPERS=('int_pow','int_sqrt','num_digits','crc16','crc7_be')
QUESTIONS={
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
    first=read(1,'objcheck')
    if kind in ('readers','parity'):need(first==read(1,'audit'),'Readers disagree')
    if kind in ('repeat','parity'):need(first==read(2,'objcheck'),'Non-reproducible function')
    if kind.endswith('dependencies'):
        need(all(0<=off<=first['size']-4 and typ in ('R_X86_64_PLT32','R_X86_64_PC32') and
                 re.fullmatch('__x86_return_thunk-0x0*4',sym) for off,typ,sym in first['relocations']),'Review relocation dependencies')
    return dict(**item,observed=first)

def eligible(state,c,series,stopped=False):
    history=state.get('verified',[])
    if not (c and not stopped and state.get('active') and state.get('limit')==state.get('count')==len(history)==16
            and state.get('series')==series and state.get('batch') and c['result']['stage']==5):return False
    selected=state['initial_build']; seen=set()
    if state['head']!=history[-1]['head']:return False
    for v in history:
        if v['previous']!=selected or v['id'] in seen or v['status'] not in ('linked','reviewed'):return False
        if v['status']=='linked':selected=v['build']
        elif selected!=v['build']:return False
        seen.add(v['id'])
    return selected==c['id'] and (selected==state['initial_build'] or c['batch']==state['batch']) and len({v['head'] for v in history})==16

def verify_batch(state,c,rows,series):
    need(eligible(state,c,series),'Incomplete, stale or duplicate batch')
    history=state['verified']
    for row,v in zip(rows[-16:],history,strict=True):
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
    return dict(pilot=dict(n=len(linked),d=5,percent=20*len(linked)),configured=inventory.summary(c,linked))
