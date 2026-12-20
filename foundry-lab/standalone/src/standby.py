"""Local owner commands for one Foundry controller. No proxy or provider needed for manual qualification."""
import argparse, json, os, re, sqlite3, sys, time, urllib.error
from host import BASE, STORE, UNIT, ctl, demand, sha, encode
from owner import dashboard, display, wait_for, ensure_state
import cycle, journal, packets, turn_worker


def verify_journal(job=None):
    with sqlite3.connect((STORE/'journal.sqlite').as_uri()+'?mode=ro',uri=True) as db:
        prev='0'*64;expected=None
        for i,(n,body,h) in enumerate(db.execute('select n,body,chain from events order by n'),1):
            demand(i==n and journal.digest(prev,body)==h,'Journal chain mismatch')
            prev=h
            if job:
                event=json.loads(body)
                if event.get('job')==job['id'] and 'snapshot' in event:expected=event['snapshot']
        if job:demand(expected==journal.hashlib.sha256(encode(job).encode()).hexdigest(),'Job snapshot mismatch')
        return prev


def status(s):
    c=s['relay']['cycle']; manifest=BASE/'standalone.json';m=json.loads(manifest.read_text())
    changed=[name for name,h in m['files'].items() if not (BASE/name).is_file() or sha(BASE/name)!=h]
    r=s['relay']
    current=s.get('running_cycle',c.get('release'))
    return dict(sweep=s.get('sweep',{}),checks=c.get('qualification',{}).get('coverage',{}) if c.get('qualification',{}).get('build')==c.get('selected') else {},installed=m['version'],running=current,bundle=s['bundle'],series=s.get('series'),phase=s['phase'],
                ready=s.get('ready',False),stale=bool(changed or current!=m['version'] or s.get('running_digest')!=sha(manifest)),
                changed=changed,build=c.get('selected'),promotion=c.get('promotion'),providers=s['relay']['clients'],
                queue=len(s['queue']),worker=bool(s['worker']),turn_active=s['relay']['active'],
                provider=r['provider'],remaining=max(0,r['limit']-r['count']) if r['limit'] else None,
                mode='continuous' if not r['limit'] else 'fixed',pilot=c.get('pilot'),configured=c.get('configured'),candidates=c.get('candidates'),
                run={k:r.get(k) for k in ('batch','phase','count','limit','batch_size','batches','qualify','task','message','models','verified','job_id','job_state','checkpoint_at','checkpoint')},
                next=c.get('next'))


def verify(s):
    summary=status(s)
    demand(not summary['stale'] and summary['promotion']=='HOLD' and s['bundle']==(BASE/'proof/runtime.sha256').read_text().strip(),'Stale installation or unexpected bundle')
    demand(0<=time.time()-s['heartbeat']<=7 and not s['error'],'Controller heartbeat or health failure')
    x=turn_worker.exchange('verify-ledger')
    demand(x.get('verified') and x.get('head')==s['relay']['live_head'] and x.get('promotion')=='HOLD','Ledger differs')
    demand(s['phase']=='paused' and s['guard'] or s['phase']=='open' and summary['ready'],'Local gate unavailable')
    return dict(**summary,journal=verify_journal(),ledger=x['head'],entries=x['entries'])


def evidence(job_id):
    demand(re.fullmatch('[0-9a-f]{12}',job_id or ''),'Expected a job ID')
    def page(**args):return dashboard('evidence',dict(job=job_id,**args))
    j=page()['job'];demand(j['id']==job_id,'Unexpected job');verify_journal(j)
    summaries=[]
    for i,a in enumerate(j['attempts'],1):
        if a.get('status')=='running':continue
        if not a.get('sha256'):
            demand(a['status'] in ('interrupted','failed'),'Missing serial digest')
            summaries.append(dict(tag=a['tag'],step=a['step'],state=a['status'],pages=0,sha256=None))
            continue
        pos=0;pages=0
        while True:
            p=page(attempt=i,offset=pos);pages+=1
            demand(p['job']==j and p.get('offset')==pos and p['attempt']==i,'Evidence changed during paging')
            cursor=p.get('next')
            if cursor is None:break
            demand(type(cursor)==int and pos<cursor<=8388608 and pages<700,'Invalid evidence cursor');pos=cursor
        demand(re.fullmatch('[0-9a-f]{24}',a['tag']),'Invalid tag')
        log=STORE/'logs'/(a['tag']+'.log');demand(log.resolve()==log and sha(log)==a['sha256'],'Log digest mismatch')
        summaries.append(dict(tag=a['tag'],step=a['step'],state=a['status'],pages=pages,path=str(log),sha256=a['sha256']))
    return j,summaries


def verdict(j,state):
    if j['state']=='complete':
        q=state['relay']['cycle']['qualification']
        demand(j['kind']=='qualification' and q.get('job')==j['id'] and q['state']=='complete' and j['series']==state['series'] and
               j['qualification']['build']==state['relay']['cycle']['selected'] and j['bundle']==state['bundle'] and
               not j.get('skipped') and not j.get('quarantine') and len(j['done'])==len(j['plan'])==4,'Incomplete or stale qualification')
        proof=cycle.qualified_summary(j);verify(state);return 0 if proof['coverage']['complete'] else 2
    if j['state']=='failed':return 1
    if j['state'] in ('cancelled','blocked') or state['phase']!='open':return 2
    return None


def run(a):
    v=a.command
    if v=='serve':
        import controller
        controller.serve();return {},0
    if v=='open':ctl('start',UNIT);display();return {},0
    s=dashboard();r=s['relay'];c=r['cycle']
    if v=='requalify':
        current=s.get('sweep',{});jid=a.job or current.get('id','')
        if a.all:
            demand(not a.action and not a.job,'Choose start or job control')
            return dashboard('sweep',dict(action='start',previous=jid)),0
        if a.action=='evidence':return dashboard('sweep_report',dict(id=jid)),0
        if a.action in ('pause','resume','cancel'):
            demand(a.job,'Specify --job ID')
            return dashboard('sweep',dict(action=a.action,id=jid)),0
        demand(not a.action and (not a.job or a.job==current.get('id')),'Use evidence --job ID for history')
        return current,0
    if v=='status':return status(s),0
    if v in ('verify','doctor'):return verify(s),0
    if v=='jobs':return {'jobs':[{k:j.get(k) for k in ('id','kind','state','attempts','finished','count')} for j in s['recent']]},0
    if v=='diagnose':
        with sqlite3.connect((STORE/'journal.sqlite').as_uri()+'?mode=ro',uri=True) as db:
            row=db.execute("select id from jobs where json_extract(data,'$.state')='failed' and json_extract(data,'$.kind')='qualification' and json_extract(data,'$.series')=? order by rowid desc limit 1",(s['series'],)).fetchone()
        demand(row,'No failed qualification in this series')
        j,_=evidence(row[0]);demand(j['series']==s['series'] and j['state']=='failed','Stale failure')
        q=c['qualification'] or {};current=q.get('job')==j['id']
        import guest_recovery
        failed=next((a for a in reversed(j['attempts']) if a['status']=='failed'),None)
        diagnosis=guest_recovery.serial_report(failed)[0] if failed and failed.get('sha256') else {}
        kind=q.get('failure_kind') if current else (j.get('triage') or [diagnosis])[-1].get('kind')
        return dict(job_id=j['id'],series=j['series'],selected_build=j['qualification']['build']==c['selected'],classification=kind,counts=diagnosis.get('hits'),**packets.packet(j)),0
    if v in ('evidence','report','wait'):
        until=time.monotonic()+a.timeout
        blocked_since=None
        while True:
            if v=='wait':
                j=dashboard('evidence',{'job':a.job})['job']
                # Slot recovery runs on the next worker tick after a capture fault.
                if j['state']=='blocked':
                    blocked_since=blocked_since or time.monotonic()
                else:blocked_since=None
                recovering=blocked_since is not None and time.monotonic()-blocked_since<3
                if (recovering or j['state'] in ('queued','running')) and s['phase']=='open':
                    if time.monotonic()>=until:return dict(job_id=a.job,state='timeout'),3
                    time.sleep(.8);s=dashboard();continue
            j,logs=evidence(a.job);s=dashboard()
            out=dict(job_id=j['id'],state=j['state'],verified_slots=len(j['done']),attempts=logs,promotion='HOLD')
            if j['state']=='failed':out['diagnosis']=packets.packet(j)
            if v=='wait':return out,verdict(j,s)
            if v=='report' and j['state']=='complete':verdict(j,s)
            return out,0
    if v in ('pause','resume'):
        if v=='resume':verify(s)
        dashboard(v);goal='paused' if v=='pause' else 'open'
        return status(wait_for(lambda:ensure_state(goal),90)),0
    if v=='cancel':
        demand(a.job,'Expected a job ID');dashboard('cancel',dict(job=a.job));return dict(job_id=a.job,state='cancelled'),0
    if v=='turn' and a.action in ('extend','resume'):
        return status(dashboard('turn_'+a.action,dict(batch=r['batch'],head=r['head']))),0
    if v=='turn' and a.action=='stop':dashboard('turn_stop',dict(batch=r['batch']));return {'requested':'stop'},0
    verify(s)
    fields=dict(head=r['live_head'],batch=r['batch'],ticket=r['ticket'])
    models={k:v for k,v in [('codex',a.codex_model),('claude',a.claude_model)] if v is not None}
    if models and (v=='turn' or a.review_provider):fields['models']=models
    if v=='qualify':
        fields['build']=c['selected']
        if a.review_provider:fields['review_provider']=a.review_provider
        out=dashboard('turn_qualify',fields);demand(out.get('job_id'),'No job acknowledgement. Inspect jobs before retrying')
        return dict(job_id=out['job_id'],review_provider=a.review_provider),0
    if v=='reset':
        demand(a.series and a.series==s['series'],'Confirm exact series with --series');fields['build']=c['selected'];op='turn_reset'
    elif v=='turn' and a.action=='resolve':
        demand(r.get('resolution'),'No resolution pending');fields.update(r['resolution']);op='turn_resolve'
    else:
        demand(v=='turn' and a.action=='start' and a.provider,'Choose an explicit provider');op='turn_start'
        print(encode(dict(provider=a.provider,maximum_additional_turns=a.limit*a.batches)),file=sys.stderr)
        fields.pop('ticket');fields.update(provider=a.provider,batches=a.batches,qualify=a.limit==16 if a.qualify is None else a.qualify,limit=a.limit,start='current',retry=r['last_tag'] if r['retry'] else '')
    return status(dashboard(op,fields)),0


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser();p.add_argument('command',nargs='?',default='open',choices='open serve doctor status jobs verify pause resume diagnose qualify requalify evidence report wait cancel turn reset'.split())
    p.add_argument('action',nargs='?',choices=['start','stop','resolve','resume','extend','pause','cancel','evidence']);p.add_argument('--all',action='store_true',help='Force a fresh local sweep with requalify');p.add_argument('--json',action='store_true');p.add_argument('--latest',action='store_true');p.add_argument('--job');p.add_argument('--series')
    p.add_argument('--batches',type=int,choices=range(1,17),default=1)
    p.add_argument('--qualify',action=argparse.BooleanOptionalAction)
    p.add_argument('--timeout',type=int,default=1800);p.add_argument('--limit',type=int,choices=[0,1,2,4,8,16],default=1)
    for name in ('--provider','--review-provider'):p.add_argument(name,choices=['codex','claude','alternate'])
    for name in ('codex','claude'):p.add_argument('--'+name+'-model',help='Model ID or empty string for CLI default')
    a=p.parse_args()
    try:
        out,code=run(a)
        if out:print(json.dumps(out,indent=None if a.json else 2))
        return 4 if code is None else code
    except urllib.error.HTTPError as e:
        print(encode(dict(error='Controller refused the request. Check status and jobs before retrying.',http=e.code)));return 4
    except Exception as e:
        print(encode(dict(error=str(e)[:220] if isinstance(e,ValueError) else type(e).__name__,state='unavailable')));return 4
if __name__=='__main__':sys.exit(main())
