#!/usr/bin/env python3
"""Foundry file ledger. Python 3.11+. No network dependencies."""
import argparse,os,sys,json,datetime,fcntl,contextlib,re,tempfile,hashlib
from pathlib import Path
from check import ROOT as P,need,sha,read
HAND='HANDOFF-KF-738.md'
PLAN=read(P/'plan.json')
CASES={t['id']:t for t in PLAN}
LOG=P/'ledger.jsonl'
HEAD=P/'ledger.head'
ZERO='0'*64
MODELS=('Codex','Claude')
def canon(obj):return json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
def digest(f):
    with f.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='microseconds')
def safe(path,write=False):
    need(not path.is_absolute() and path.parts and '..' not in path.parts,'unsafe path')
    target=P/path
    q=P
    for x in path.parts:
        q/=x
        need(not q.is_symlink(),'symlink refused '+str(q))
    if write:target.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    return target
def fsdir(p):
    f=os.open(p,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(f)
    finally:os.close(f)
def write(p,b,replace=False):
    safe(p.relative_to(P),True)
    if isinstance(b,str):b=b.encode()
    fd,n=tempfile.mkstemp(dir=p.parent,prefix='.staging-')
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(b);f.flush();os.fsync(f.fileno())
        if replace:os.replace(n,p)
        else:os.link(n,p)
        fsdir(p.parent)
    finally:Path(n).unlink(missing_ok=True)
@contextlib.contextmanager
def lock(name='.ledger.lock'):
    with safe(Path(name)).open('ab') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
def newfile(path,raw):
    f=safe(Path(path),True)
    if f.exists():need(f.is_file() and f.read_bytes()==raw,'conflicting receipt '+str(path))
    else:write(f,raw)
    return f
def anchor(rows):
    return next((r['hash'] for r in reversed(rows) if r['type']=='work'),ZERO)
def latest(rows):
    result={}
    for r in rows:
        if r['type']!='work':continue
        key=r['case']
        if key in result:
            stale={key}
            for _ in range(len(CASES)):
                nxt={k for k in result if set(CASES[k]['after'])&stale}-stale
                if not nxt:break
                stale.update(nxt)
            for k in stale-{key}:
                if result[k]['state']=='DONE':result[k]=dict(result[k],state='RECHECK')
        result[key]=r
    return result
def reviews(rows):
    a=anchor(rows)
    return {r['actor']:r for r in rows if r['type']=='review' and r['snapshot']==a}
def closed(rows):return bool(rows and rows[-1]['type']=='close')
def ready(rows):
    rev=reviews(rows)
    return all(latest(rows).get(t,{}).get('state')=='DONE' for t in CASES) and all(rev.get(a,{}).get('state')=='agree' for a in MODELS)
def rows_checked(allow_missing_view=False):
    safe(Path('ledger.jsonl'));safe(Path('ledger.head'))
    rows=[]
    current=ZERO
    cache={}
    for n,b in enumerate(LOG.read_bytes().splitlines(keepends=True),1):
        d=json.loads(b)
        need(b==canon(d)+b'\n' and d['seq']==n and d['prev']==current and not closed(rows),'ledger order at '+str(n))
        current=d.pop('hash')
        need(sha(canon(d))==current,'changed ledger row '+str(n))
        d['hash']=current
        need(d['snapshot']==anchor(rows),'snapshot at '+str(n))
        if d['type']=='review':need(d['actor'] in MODELS and d['state'] in ('agree','dispute','inconclusive'),'review')
        elif d['type']=='work':need(d['case'] in CASES and d['state'] in ('DONE','OPEN','BLOCKED','FAILED','RUNNING','REPORTED'),'work')
        elif d['type']=='close':need(ready(rows),'incomplete closure')
        else:raise ValueError('unknown row type')
        need(d['artifacts'] and d['note'].strip(),'missing receipt')
        for e in d['artifacts']:
            f=safe(Path(e['path']))
            if e['path']==HAND and d['type']=='close' and not f.exists():f=safe(Path('completed')/HAND)
            if f not in cache:
                need(f.is_file(),'missing '+str(f))
                cache[f]=digest(f)
            need(cache[f]==e['sha256'],'changed receipt '+str(f))
        rows.append(d)
    need(rows and rows[0]['case']=='BASE','missing base')
    need(HEAD.read_text()==current+'\n','head differs. Preserve ledger and head, compare the last durable checkpoint before recovery.')
    frozen=read(safe(Path('baseline.json')))
    need(rows[0]['artifacts'][0]['path']=='baseline.json','missing baseline')
    need([p['id'] for p in PLAN]==list(CASES),'duplicate case')
    for name,h in frozen.items():
        f=safe(Path(name))
        if name==HAND and closed(rows):
            done=safe(Path('completed')/HAND)
            if done.exists():f=done
        need(f.is_file() and digest(f)==h,'base changed '+name)
    if not allow_missing_view:
        need(safe(Path('README.md')).read_text()==view(rows),'checklist differs. Preserve changes and use refresh.')
    return rows
def view(rows):
    last=latest(rows);rv=reviews(rows)
    state='ARCHIVED' if closed(rows) else 'OPEN'
    n=sum(v['state']=='DONE' for v in last.values())
    boots=sum(v['state']=='DONE' for k,v in last.items() if k.startswith('BOOT-'))
    link=('completed/' if closed(rows) else '')+HAND
    lines=['# Kernel Foundry testing · Linux 7.3.8','',f'**{state}** · {n}/{len(CASES)} tasks complete · {boots}/12 distro boots accepted · **Promotion held**','',
           f'[Read the handoff]({link}) · [Agent rules](AGENTS.md) · [File map](FILETREE.md)','',
           'This view comes from ledger.jsonl. Add evidence through tools/track.py. A check mark records that exact task only.','',
           '## Review checkpoint','',f'Evidence snapshot `{anchor(rows)}`','']
    for a in MODELS:
        lines.append('- ['+('x' if rv.get(a,{}).get('state')=='agree' else ' ')+'] '+a+' · '+rv.get(a,{}).get('state','awaiting independent review'))
    group=None
    for task in PLAN:
        if group!=task['group']:
            group=task['group'];lines+=['','## '+group,'']
        k=task['id'];v=last.get(k,{});s=v.get('state','OPEN')
        lines.append('- ['+('x' if s=='DONE' else ' ')+'] `'+k+'` '+task['task']+('  · **'+s+'**' if s!='DONE' else '')+('  · #'+str(v['seq']) if v else ''))
    lines+=['','## Latest entries','']
    for d in rows[-10:][::-1]:
        note=re.sub(r'[\x00-\x1f]',' ',d['note']).replace('<','&lt;').replace('>','&gt;')
        lines.append(f"- #{d['seq']} · {d['utc']} · {d['actor']} · {d['case']} · {d['state']}  \n  {note}")
    lines+=['','Full history and hashes are in `ledger.jsonl`. Rows use the time of recording in UTC. Original run times stay in the receipts.','']
    return '\n'.join(lines)
def refresh(rows):
    v=safe(Path('README.md'))
    raw=view(rows).encode()
    if v.exists() and v.read_bytes()!=raw:
        newfile('history/views/'+sha(v.read_bytes())+'.txt',v.read_bytes())
    if not v.exists() or v.read_bytes()!=raw:write(v,raw,True)
    if closed(rows) and (P/HAND).is_file():
        src=safe(Path(HAND));dst=safe(Path('completed')/HAND,True)
        if not dst.exists():os.link(src,dst);fsdir(dst.parent)
        need(src.samefile(dst),'existing completion would be overwritten')
        src.unlink();fsdir(src.parent)
    if (P/'.kf738-install.json').exists():
        from mirror import sync
        sync()
def receipt(p):
    f=safe(Path(p))
    need(f.is_file() and f.stat().st_size>0,'missing or empty evidence '+str(p))
    h=digest(f)
    if str(p)!='baseline.json' and str(p) not in read(P/'baseline.json'):
        f=newfile('vault/'+h,f.read_bytes())
        need(digest(f)==h,'receipt changed during copy')
    return dict(path=f.relative_to(P).as_posix(),source=str(p),sha256=h)
def add(rows,case,state,actor,note,paths,kind='work'):
    need(not closed(rows),'already archived')
    need(actor in (*MODELS,'owner','AssCode','controller','installer','collector') and 0<len(note.strip())<=1600 and paths,'actor, note and receipts required')
    if kind=='work':
        need(case in CASES and state in ('OPEN','REPORTED','RUNNING','BLOCKED','FAILED','DONE'),'bad case or state')
        if state=='DONE':
            for x in CASES[case].get('after',[]):
                need(latest(rows).get(x,{}).get('state')=='DONE','prerequisite '+x)
    elif kind=='review':
        need(actor in MODELS and state in ('agree','dispute','inconclusive'),'invalid reviewer or verdict')
    else:need(kind=='close' and ready(rows),'review or checks outstanding')
    d=dict(seq=len(rows)+1,prev=rows[-1]['hash'] if rows else ZERO,utc=utc(),type=kind,
           actor=actor,case=case,state=state,note=note,snapshot=anchor(rows),artifacts=[receipt(x) for x in paths])
    d['hash']=sha(canon(d))
    with LOG.open('ab') as f:
        f.write(canon(d)+b'\n');f.flush();os.fsync(f.fileno())
    write(HEAD,d['hash']+'\n',True)
    rows.append(d)
    refresh(rows)
def record(case,state,actor,note,paths):
    with lock():
        rows=rows_checked()
        need(case!='BASE','base is frozen')
        if state=='DONE':
            need(case not in ('LIVE','SCAN','PRIOR','ORIGINAL') and not case.startswith(('BOOT-','KVM-')),'use the dedicated collector')
        add(rows,case,state,actor,note,paths)
def review(r,path):
    v=read(safe(Path(path)))
    actor=v['actor'];a=anchor(r)
    need(v['snapshot']==a and a!=ZERO and v['handoff']==HAND,'stale snapshot or wrong handoff')
    need(isinstance(v['model'],str) and v['model'].strip() and isinstance(v['notes'],str) and len(v['notes'].strip())>=32,'model and substantive findings required')
    need(v['verdict'] in ('agree','dispute','inconclusive') and actor in MODELS,'review')
    need(v['observations'] and isinstance(v['observations'],dict) and all(c in CASES and isinstance(s,str) and len(s.strip())>10 for c,s in v['observations'].items()),'provide per-case observations')
    if v['verdict']=='agree':
        need(set(v['observations'])==set(CASES) and all(latest(r).get(x,{}).get('state')=='DONE' for x in CASES),'open checks or incomplete review')
        need(v['disagreements']==[],'unresolved objection')
        for who,x in reviews(r).items():
            if who!=actor:
                other=read(P/x['artifacts'][0]['path'])
                need(other['observations']!=v['observations'],'copied review')
    add(r,'REVIEW',v['verdict'],actor,v['notes'],[path],'review')
def main():
    os.umask(0o077)
    arg=argparse.ArgumentParser(description=__doc__)
    subs=arg.add_subparsers(dest='op',required=True)
    for x in ['verify','refresh','close','status','snapshot']:subs.add_parser(x)
    p=subs.add_parser('record')
    for name in ('case','state','actor','note'):p.add_argument(name)
    p.add_argument('paths',nargs='+')
    subs.add_parser('review').add_argument('path')
    subs.add_parser('boot').add_argument('path')
    a=arg.parse_args()
    if a.op=='record':return record(a.case,a.state,a.actor,a.note,a.paths)
    with lock():
        r=rows_checked(a.op=='refresh')
        if a.op=='refresh':refresh(r)
        if a.op=='review':review(r,a.path)
        if a.op=='boot':
            from matrix import credit
            credit(r,a.path,sys.modules[__name__])
        if a.op=='close':
            need(not (P/'completed'/HAND).exists(),'completion collision')
            add(r,'ARCHIVE','CLOSED','owner','Both reviews agreed on the full snapshot. Kernel promotion remains held.',[HAND],'close')
        if a.op=='snapshot':print(anchor(r));return
        if a.op=='status':print(view(r));return
        print('Verified',len(r),'ledger entries ·',len(reviews(r)),'current reviews · promotion held')
if __name__=='__main__':
    try:
        main()
        if sys.argv[1] in ('record','review','boot','close') and (P/'local/posted').is_dir():
            from share import try_share
            try_share()
    except Exception as e:sys.exit('HOLD — '+str(e))
