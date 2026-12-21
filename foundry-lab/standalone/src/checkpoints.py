"""Continuous handoff. A durable admission intent precedes yielding the provider loop."""
import threading
import checks,cycle,run_control
from host import atomic,unreal,GUARD
from turn_packet import need,pack,digest

WAIT='checkpoint_wait'

def due(d,empty=False):
    n=d['count'];last=d.get('checkpoint_at',0)
    return d['limit']==0 and ((n>last and (empty or n%16==0)) or (empty and n==last==0 and not d.get("initial_checked"))) and not d.get('review_job')

def covered(q,c):
    a=q.get('coverage',{})
    return (q.get('build')==c['id'] and q.get('state')=='complete' and not a.get('gaps') and not a.get('errors') and not a.get('untested')
            and set(a.get('direct',()))==set(c['result']['linked']) and bool(a.get('direct')))

def freeze(d,c,actor,empty):
    n=d['count'];last=d.get('checkpoint_at',0)
    need(due(d,empty) and n<=16*(last//16+1),'Skipped checkpoint')
    key=digest(pack([d['series'],d['batch'],n,checks.CONTRACT]).encode())[:12]
    return dict(id=key,start=last,end=n,tail=empty,chain=d['verified'][last:n],head=d['head'],batch=d['batch'],
                series=d['series'],initial=d['initial_build'],start_build=d['verified'][last]['previous'] if n else d['initial_build'],build=c['id'],
                config=c['result']['config'],images=c['result']['images'],contract=checks.CONTRACT,
                provider=d['provider'],models=d['models'],next_actor=actor)

def validate(d,c,rows):
    from turns import next_actor
    cp=d['checkpoint']; actor=next_actor(d['provider'],rows[-1]['actor'].lower())
    need(cp==freeze(d,c,actor,cp['tail']),'Checkpoint binding changed')
    if not cp['end']:
        need(cp['tail'] and not d['verified'] and d['batch'] and d['series']==cycle.series_id() and
             rows[-1]['hash']==d['head'] and c['id']==d['initial_build'] and c['result']['stage']>=5,'Invalid idle selection')
        cycle.validate(c,rows)
    else:run_control.verify_batch(dict(d,active=True),c,rows,cycle.series_id())

def prepare(r,rows,entry,empty=False):
    from turns import next_actor
    d=r.d
    if not due(d,empty):return False
    r.guard(d['head']);c=cycle.read_current()
    if not c or c['result']['stage']<5:return False
    cp=freeze(d,c,next_actor(d['provider'],entry['actor']),empty)
    validate(dict(d,checkpoint=cp),c,rows)
    if covered(cycle.last_qualification(),c) or (d.get('rollbacks') and good(r.lab,d.get('good'),rows)==c):
        r.lab.book.event('lab','Checkpoint verified',f"{d['count']} verified turns · selected build already qualified · no new boots",batch=d['batch'])
        r.save(good=bookmark(r.lab) or d.get('good'),initial_checked=True,checkpoint_at=d['count'],checkpoint=None,message='Current probes already verified')
        return False
    with r.lock:
        need(not r.finish.is_set() and not r.cancel.is_set() and not unreal(),'Checkpoint stopped')
        r.save(checkpoint=cp,phase=WAIT,message='Waiting for local qualification '+cp['id'])
    return True

def poll(r):
    """Called only by the idle guest worker. Never wait for a provider while holding its lock."""
    from turns import head,status_rows,check_lab
    d=r.d;lab=r.lab
    if d['phase']!=WAIT or not r.quiet.is_set() or lab.pending or lab.busy or lab.sweep.active():return
    if lab.stop.is_set() or GUARD.exists() or unreal() or lab.phase!='open':return
    try:
        rows=status_rows();c=cycle.read_current();validate(d,c,rows)
        with r.lock:
            if r.d!=d or r.finish.is_set() or r.cancel.is_set():return
            check_lab(lab.status());need(d['head']==head() and cycle.read_current()==c,'Checkpoint selection changed')
            job=cycle.auto_job(lab,d)
        if not job:
            try:cycle.qualification(r,rows,c['id'],True)
            except Exception:
                if not cycle.auto_job(lab,d):raise
            return
        with r.lock:
            if r.d!=d or r.finish.is_set() or r.cancel.is_set():return
            q=cycle.last_qualification()
            need(q.get('job')==job['id'],'Checkpoint superseded')
            rollbacks=d.get('rollbacks',[]);base=d.get('good')
            if job['state']=='failed':
                failure=quarantine(r,d,c,rows,job,q);c=base['selection'];rollbacks=rollbacks+[failure]
            else:
                need(job['state']=='complete' and covered(q,c),'Checkpoint '+job['id']+' incomplete. Inspect evidence before continuing.')
                base=bookmark(lab)
            need(cycle.kit.read(cycle.ROOT/'qualifications'/q['receipt'])==job,'Checkpoint receipt mismatch')
            lab.book.verify();check_lab(lab.status())
            need(not unreal() and not lab.pending and head()==d['head'] and cycle.read_current()==c,'Checkpoint guard changed')
            r.quiet.clear()
            try:
                r.save(rollbacks=rollbacks,good=base,initial_checked=True,checkpoint_at=d['count'],checkpoint=None,job_id=job['id'],active=True,phase='verifying',message='Checkpoint verified' if job['state']=='complete' else 'Failed build quarantined. Continuing independent work.')
                threading.Thread(target=r.run,args=(dict(start='current',head=d['head'],retry=''),),daemon=True).start()
            except Exception:r.quiet.set();raise
    except Exception as exc:
        with r.lock:
            if r.d['phase'] in (WAIT,'verifying'):r.save(active=False,phase='held',message=str(exc)[:300])

LABEL='Automatic checkpoint quarantine'

def bookmark(lab):
    c=cycle.read_current();q=cycle.last_qualification()
    if c and covered(q,c):
        job=lab.book.get(q['job'])
        if job.get('series')==cycle.series_id() and job['bundle']==lab.bundle and job==cycle.kit.read(cycle.ROOT/'qualifications'/q['receipt']):
            return dict(selection=c,job=job['id'],receipt=q['receipt'])

def good(lab,record,rows):
    need(record,'No previously qualified base in this continuous run')
    c=record['selection'];job=lab.book.get(record['job']);path=cycle.ROOT/'qualifications'/record['receipt']
    need(path.parent==cycle.ROOT/'qualifications' and path.name==job['id']+'-'+cycle.sha(cycle.kit.checked(path))+'.json' and
         job==cycle.kit.read(path) and job['state']=='complete' and job.get('series')==cycle.series_id() and job['bundle']==lab.bundle,'Previous receipt changed')
    need(c['id']==cycle.kit.hashval({k:v for k,v in c.items() if k!='id'}) and job['qualification']['build']==c['id'] and
         job['qualification']['images']==c['result']['images'] and covered(dict(cycle.qualified_summary(job),state='complete'),c),'No verified rollback image')
    cycle.verified_images(c,rows)
    return c

def quarantine(r,d,c,rows,job,q):
    from turns import head,check_lab
    lab=r.lab;last=good(lab,d.get('good'),rows)
    need(last['id']!=c['id'] and last['row']<c['row'] and job['state']=='failed' and job==cycle.kit.read(cycle.ROOT/'qualifications'/q['receipt']),
         'Failure on the only trusted selection. Inspect the failed receipt.')
    links=[v for v in d['verified'] if v['status']=='linked' and v['seq']>last['row']]
    need(links and links[0]['previous']==last['id'] and links[-1]['build']==c['id'],'Failed branch is not bound to the previous pass')
    cutoff=d['count'];failure=dict(job=job['id'],failed=c['id'],base=last['id'],at=cutoff,head=d['head'],
        series=d['series'],batch=d['batch'],links=[v['head'] for v in links],receipt=q['receipt'],reason=q.get('failure_kind','Qualification failed'))
    check_lab(lab.status());need(head()==d['head'] and cycle.read_current()==c and not unreal() and not r.finish.is_set() and not r.cancel.is_set(),'Quarantine guard changed')
    lab.book.event('lab',LABEL,'Failed candidate excluded. Restoring the last verified image.',rollback=failure)
    atomic(cycle.CURRENT.with_name('quarantine-'+last['id']+'.json'),pack(failure))
    atomic(cycle.CURRENT,pack(last))
    return failure
