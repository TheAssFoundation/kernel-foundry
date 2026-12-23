import cycle,run_control,checkpoints,work_state
"""Owner-only handoff coordinator inside the existing Foundry Lab controller."""
import json, os, re, time, threading, secrets, shutil
from host import STORE, GUARD, atomic, unreal
from journal import now, stamp
from turn_packet import BRIEF, ledger_receipt, make_packet, check_result, pack, digest, need
import turn_worker as client
import reconcile, retry_guard, fresh

ROOT=STORE/'KernelFoundryTesting'
DIR=client.DIR
STATE=DIR/'status.json'
CLAIMS=DIR/'claims'
BUNDLE='636db359b2c64ccaa62daea6b2b379c321505f35637ac62d5c284ee240c8b635'
# The last pre-Exchange record had a different journal format. No general suffix matching.
LEGACY=('f3e1cb67f148db51699580f2a9ae98cc111274e6baeffb66a8008867a7e0556c',
        'd52507a56e313ee0d308e4444ffe13b62341dcd91901cfd0fa607dd86aa43c36')
INTERVAL=8
GRACE=24
ACTORS={'codex':'claude','claude':'codex'}
KEY=re.compile('[0-9a-f]{64}')
class Halt(Exception):pass
class InvalidProposal(ValueError):pass

def next_actor(provider,previous):
    need(previous in ACTORS and provider in ('alternate',*ACTORS),'Unknown handoff provider')
    return ACTORS[previous] if provider=='alternate' else provider

def head():
    p=ROOT/'ledger.head'
    need(p.resolve()==p and p.stat().st_size<=66,'Ledger head unavailable')
    h=p.read_text().strip()
    need(KEY.fullmatch(h),'Unexpected ledger head')
    return h

def check_lab(s):
    need(s['phase']=='open' and not s['guard'] and not s.get('standby') and not s['error']
         and not s['engine'] and not GUARD.exists(),'Lab paused, unavailable or Unreal detected')
    need(s['bundle']==BUNDLE and s['coverage']['promotion']=='HOLD','Diagnostic bundle or promotion status changed')
    need(0<=now()-s['heartbeat']<=6,'Monitor heartbeat delayed. Check the controller before resuming.')
    need(s['ready'],'Worker or ledger verification unavailable. Check doctor and verify before resuming.')
    need(s.get('sweep',{}).get('deferred') or s.get('sweep',{}).get('state') not in ('queued','running','paused'),'Local sweep reserved')
    need(not s['queue'] and not s['worker'],'A guest job has priority. Resume auto handoff when the queue is empty.')
    r=s['resources']
    need(0<r['cpus']<=r['hostcpus']//2 and 0<r['ram']<=r['hostram']//2,'Unexpected desktop resource limits')

def status_rows():
    s=client.exchange()
    check_lab(s)
    x=s.get('ledger',{})
    need(x.get('verified') is True and x.get('promotion')=='HOLD' and x.get('closed') is False,
         'Ledger verification failed or the handoff is closed. '+str(x.get('error',''))[:200])
    rows=read_rows()
    need(len(rows)==x['entries'] and rows[-1]['hash']==x['head'],'Ledger changed during verification')
    return rows

def read_rows():
    rows=[json.loads(b) for b in (ROOT/'ledger.jsonl').read_bytes().splitlines()]
    need(rows and rows[-1]['hash']==head(),'Ledger changed during verification')
    prev='0'*64
    for i,row in enumerate(rows,1):
        obj=row.copy()
        h=obj.pop('hash')
        need(row['seq']==i and row['prev']==prev and digest(json.dumps(obj,ensure_ascii=True,separators=(',',':'),sort_keys=True,allow_nan=False).encode())==h,'Ledger changed on readback')
        prev=h
    return rows

def matches(row,e):
    if e['label']!='Note' or e['actor']!=row['actor'].lower():
        return False
    if (row['hash'],e['chain'])==LEGACY:
        return row['seq']==39 and e['n']==8 and e['actor']=='codex' and e['text'].endswith('\nLedger #39 '+row['hash'])
    return e['text']==f"KFT738 #{row['seq']} {row['hash']} | {row['case']} {row['state']} | HOLD\n{row['note']}"

def journal_match(book,row,min_n=0):
    need(row['type']=='work' and row['actor'] in ('Claude','Codex') and
         row['state'] in ('REPORTED','DONE','BLOCKED','FAILED'),'The head is not a finished research record.')
    return reconcile.matching_event(book,row,min_n=min_n)

def admissible(row):
    # Manual legacy #39 explicitly asked the next reviewer to continue while identity was held.
    return row['state'] in ('REPORTED','DONE') or row['hash']==LEGACY[0]

def receipt_path(h):
    need(KEY.fullmatch(h),'Invalid handoff ID')
    return CLAIMS/h

def read_claim(h):
    p=receipt_path(h)
    return json.loads(p.read_text()) if p.is_file() else {}

def claim(h,tag,phase,provider='alternate'):
    p=receipt_path(h)
    body=pack(dict(at=stamp(),tag=tag,phase=phase,provider=provider))+'\n'
    if phase=='started' and not p.exists():
        with p.open('x') as f:
            f.write(body);f.flush();os.fsync(f.fileno())
        fd=os.open(p.parent,os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)
    else:atomic(p,body)

class Relay:
    @staticmethod
    def defaults():
        return dict(active=False,phase='off',message='Ready for a verified handoff.',count=0,
                    limit=4,history=[],started=0,since=now(),actor='',batch='',attempt='',head='',seq=0,stage=0,
                    changes=0,last_outcome='',provider='alternate')

    def __init__(self,lab):
        self.lab=lab
        self.lock=lab.lock
        for path in (DIR,DIR/'claims',DIR/'runs'):
            path.mkdir(exist_ok=True,mode=0o700)
            need(path.resolve()==path and path.stat().st_uid==os.getuid(),'Invalid handoff folder')
        self.quiet=threading.Event()
        self.quiet.set()
        self.cancel=threading.Event()
        self.finish=threading.Event()
        fresh.bind(self)
        self.d=self.defaults()
        if STATE.exists():
            self.d.update(json.loads(STATE.read_text()))
            if self.d['active'] and self.d['phase']==checkpoints.WAIT:self.save(active=False)
            elif self.d['active']:
                self.save(active=False,phase='held',message='Controller restarted. The handoff stopped. Inspect the last attempt before restarting.')
        self.scan_clients()
        self.reason='Owner paused the lab'
        self.live_process=False
        self.preview={}
        self.issue=None
        self.permission=None
        cycle.ROOT.mkdir(mode=0o700,exist_ok=True)
        need(cycle.ROOT.resolve()==cycle.ROOT,'Unexpected cycle folder')
        self.original=cycle.baseline(lab)
        self.d.setdefault('changes',0)
        self.d.setdefault('last_outcome','')

    def after_pass(self):
        """Close only the idle batch covered by the current verified receipt."""
        with self.lock:
            d=self.d
            if d['active'] or not self.quiet.is_set() or d['phase'] not in ('held','stopped','incomplete','complete'):
                return
            if not d['batch'] or d['head']!=head() or self.pending_result():return
            q=cycle.last_qualification()
            if q.get('state')!='complete' or not q.get('coverage',{}).get('complete') or q['build']!=cycle.selection(self.lab):return
            j=self.lab.book.get(q['job'])
            if (j['state']!='complete' or j['head']!=d['head'] or j['series']!=cycle.series_id()
                or j['bundle']!=self.lab.bundle or j.get('turn_batch',j.get('auto_batch',d['batch']))!=d['batch']):return
            # Older manual jobs have no batch field. Never retire a later attempt.
            from datetime import datetime
            if datetime.fromisoformat(j['created']).timestamp()<=d['started']:return
            old=read_claim(d['head'])
            if old and (old.get('phase')!='rejected' or old.get('tag')!=d['attempt'] or old['at']>=j['created']):return
            if cycle.kit.read(cycle.ROOT/'qualifications'/q['receipt'])!=j:return
            self.lab.book.verify()
            cycle.qualified_summary(j)
            # Preserve the entire prior state before releasing a rejected claim.
            # Restart can finish either side of the two atomic replacements.
            archive=STATE.with_name('qualified-'+j['id']+'.json')
            if not archive.exists():atomic(archive,pack(dict(state=d,claim=old,job=j['id']))+'\n')
            saved=cycle.kit.read(archive)
            need(saved['state']==d and (not old or saved['claim']==old),'Conflicting qualified batch archive')
            if old:
                need(not archive.with_suffix('.claim').exists(),'Claim archive already exists')
                receipt_path(d['head']).rename(archive.with_suffix('.claim'))
            ready=self.defaults()
            ready.update(history=d['history'],limit=d.get('batch_size',d['limit']),provider=d['provider'],models=d.get('models') or {},
                         qualified_job=j['id'],message='Qualification passed · 4/4. Ready for a new batch.')
            atomic(STATE,pack(ready)+'\n')
            self.d=ready
            self.issue=None

    def scan_clients(self):
        self.checked=time.monotonic()
        self.catalog=client.catalog()
        self.bins={}
        for k in ACTORS:
            try:self.bins[k]=bool(client.locate(k))
            except (ValueError,OSError,TypeError):self.bins[k]=False

    def save(self,**changes):
        with self.lock:
            v={**self.d,**changes,'since':now()}
            atomic(STATE,pack(v)+'\n')
            self.d=v

    def ticket(self):
        return str(self.lab.book.history(1)[0]['n']) if self.lab.book.history(1) else '0'
    def pending_result(self):
        d=self.d
        if not d.get('batch') or not d.get('attempt') or not d.get('head') or d['head']==head():return False
        claim_data=read_claim(d['head'])
        if claim_data.get('phase')!='recording' or claim_data.get('tag')!=d['attempt']:return False
        last=read_rows()[-1]
        doc=ledger_receipt(ROOT,last)
        return bool(doc and last['prev']==d['head'] and doc['run'].get('batch')==d['batch'] and
                    doc['run'].get('series')==cycle.series_id() and doc['run']['id']==d['attempt'])

    def interrupted_retry(self,h,prior):
        """Only an owner-stopped call on the last verified input can be retried here."""
        d=self.d
        if not (prior.get('phase')=='interrupted' and d['phase']=='stopped' and not d['active']
                and d.get('verified') and len(d['verified'])==d['count'] and not d.get('review_job')
                and d['head']==h==d['verified'][-1]['head'] and prior.get('provider')==d['provider']
                and d['attempt'] and prior.get('tag')==d['attempt']):return ''
        try:
            folder=cycle.directory(d['attempt'])
            if any(os.path.lexists(folder/name) for name in ('receipt.json','exchange.json','verified.json','outcome.json')):return ''
            if cycle.kit.read(folder/'end.json')['phase']!='stopped':return ''
            return d['attempt']
        except (ValueError,OSError,KeyError,TypeError):return ''

    def public(self):
        with self.lock:
            if not self.d['active'] and time.monotonic()-self.checked>8:
                self.scan_clients()
            try:
                h=head()
                c=read_claim(h)
                if self.preview.get('hash')!=h:
                    with (ROOT/'ledger.jsonl').open('rb') as src:
                        src.seek(max(0,os.fstat(src.fileno()).st_size-196608))
                        obj=json.loads(src.read().splitlines()[-1])
                    who=obj.get('actor','').lower()
                    if obj['hash']==h:
                        self.preview=dict(actor=who,seq=obj['seq'],hash=h,state=obj.get('state'),legacy=h==LEGACY[0],next=ACTORS.get(who,'') if obj['type']=='work' else '')
            except (OSError,ValueError,KeyError,IndexError,TypeError,AttributeError):
                h='';c={}
            job=cycle.auto_job(self.lab,self.d) if run_control.automatic(self.d) and self.d.get('verified') and self.d['count']==self.d['limit'] else None
            if self.d['phase']==checkpoints.WAIT:job=cycle.auto_job(self.lab,self.d)
            return {**self.d,'pending_result':not self.d['active'] and bool(h) and self.pending_result(),'job_id':job['id'] if job else '', 'job_state':job['state'] if job else '', 'catalog':self.catalog,'defaults':client.freeze(),'brief_present':os.path.lexists(ROOT/BRIEF),'resolution':self.issue if self.issue and self.issue['head']==h and not self.d['active'] else None,
                    'ticket':self.ticket(),'cycle':cycle.public(self),'live_head':h,'preview':self.preview if self.preview.get('hash')==h else {},'finishing':self.finish.is_set() and self.d['active'],
                    'resume_interrupted':bool(self.interrupted_retry(h,c)),'claim':c.get('phase',''),'clients':self.bins,'cooldown':INTERVAL,
                    'retry':c.get('phase') in ('started','interrupted','rejected'),'last_tag':c.get('tag','')}

    def qualify(self,args,*,automatic=False):
        # Both the button and the final fixed turn re-read the same live evidence.
        # Only the controller may set automatic. The HTTP caller cannot opt into it.
        check_lab(self.lab.status())
        rows=status_rows()
        reconcile.require_settled(rows,self.lab.book)
        need(args['head']==rows[-1]['hash'] and args['batch']==self.d['batch'],'Stale qualification request')
        if not automatic:need(args['ticket']==self.ticket(),'Stale qualification request')
        return cycle.qualification(self,rows,args['build'],auto=automatic,request=None if automatic else args)

    def command(self,op,args):
        need(op=='turn_stop' or not self.lab.sweep.active(),"Finish or cancel the local sweep first")
        if self.d['phase']==checkpoints.WAIT:
            with self.lock:
                need(op=='turn_stop' and args==dict(batch=self.d['batch']),'Waiting for local checkpoint')
                self.finish.set();self.save(phase='stopped',message='Continuous handoff stopped. Retained admitted local evidence.')
            return
        if op=='turn_reset':
            return fresh.reset(self,args)
        if op=='turn_resolve':
            need(type(args)==dict and set(args)-{'provider','models'}=={'head','batch','ticket','row','record','action'}
                 and ('provider' not in args or args['action']=='retry'),'Unknown resolution')
            rows=status_rows()  # Exchange must run outside the controller lock
            with self.lock:
                issue=self.issue
                need(issue and self.quiet.is_set() and not self.d['active'] and args['batch']==self.d['batch']
                     and args['ticket']==self.ticket() and args['head']==rows[-1]['hash']==head()
                     and all(args[k]==v for k,v in issue.items()),'Stale resolution. Check the handoff again.')
                check_lab(self.lab.status())
                need(not unreal() and not self.lab.pending and not self.lab.stop.is_set(),'Lab not idle')
                if issue['action'] in ('supersede','retire'):
                    reconcile.set_aside(self,rows,issue)
                    self.issue=None
                    self.save(phase='held',message=f"Ledger #{args['row']} set aside. Evidence preserved. Start when ready.")
                    return
                prior=retry_guard.latest_failure(fresh.view(rows,self.series),blocking=True)
                need(issue['action']=='retry' and prior and prior[0]==issue['row'] and
                     rows[prior[0]-1]['hash']==issue['record'],'Blocked build changed')
                old=read_claim(args['head'])
                request=dict(limit=1,start='current',head=args['head'],batch=args['batch'],retry=old.get('tag',''),
                             provider=args.get('provider','alternate'),models=args.get('models',self.d.get('models')))
                return self._start(request,(prior[0],retry_guard.fingerprint(prior[1])))
        if op=='turn_qualify':
            # Reject a busy queue before entering the tracker. qualification()
            # repeats admission under lock after validating all input evidence.
            check_lab(self.lab.status())
            need(type(args)==dict and set(args)-{'review_provider','models'}=={'head','build','batch','ticket'},'Unknown qualification request')
            if 'review_provider' in args:
                need(args['review_provider'] in ('alternate','codex','claude'),'Unknown review provider')
                for name in ACTORS if args['review_provider']=='alternate' else (args['review_provider'],):
                    need(client.locate(name),'Review client unavailable')
            return self.qualify(args)
        with self.lock:
            if op in ('turn_extend','turn_resume'):
                d=self.d
                pending=op=='turn_resume' and self.pending_result()
                prior=read_claim(head()) if op=='turn_resume' else {}
                retry=self.interrupted_retry(d['head'],prior) if prior and not pending else ''
                expected=dict(batch=d['batch'],head=d['head'])
                if retry:expected['retry']=retry
                need(args==expected and (pending or d['head']==head()) and d.get('series')==cycle.series_id(),'Batch changed')
                check_lab(self.lab.status())
                if op=='turn_extend':
                    need(d['active'] and d['phase']=='idle_work' and not d.get('extra'),'No optional checks available')
                    self.save(extra=True,message='Checking for new evidence')
                    return
                need(self.quiet.is_set() and not d['active'] and d['phase'] in ('held','stopped','incomplete') and
                     (pending or d.get('verified')) and not d.get('review_job') and (not prior or retry),'Resume requires a clean handoff or matching interruption')
                need((pending or cycle.selection(self.lab)==d['verified'][-1]['build']) and not unreal(),'Selection changed or Unreal running')
                need(not d['limit'] or d['count']<d['limit'] or (run_control.automatic(d) and not cycle.auto_job(self.lab,d)),'Batch already finished')
                self.finish.clear();self.cancel.clear();self.quiet.clear()
                try:
                    self.save(active=True,phase='verifying',extra=d.get('extra',False) or d['phase']=='incomplete',message='Resuming verified batch')
                    threading.Thread(target=self.run,args=(dict(start='current',head=head(),retry=retry),),daemon=True).start()
                except Exception:
                    self.quiet.set();self.save(active=False,phase='held',message='Could not resume');raise
                return
            if op=='turn_stop':
                need(self.d['active'] and args=={'batch':self.d['batch']},'The batch has already changed.')
                self.finish.set()
                if not self.live_process and self.d['phase'] not in ('checking','saving'):
                    self.interrupt('Stopped by owner')
                return
            need(op=='turn_start' and type(args)==dict and set(args)-{'provider','models','batches','qualify'}=={'limit','start','head','retry','batch'},'Unknown handoff control')
            return self._start(args,None)

    def review_failed(self,job):
        """Dispatch a single read-only review. No model calls on a plain manual run."""
        req=job.get('review_request')
        if not req or job.get('state')!='failed':return
        book=self.lab.book
        with self.lock:
            if book.db.execute("""select 1 from events where json_extract(body,'$.review_job')=?
                       and json_extract(body,'$.label')='Review reserved'""",(job['id'],)).fetchone():
                return
            try:
                need(self.quiet.is_set() and not self.d['active'] and not self.lab.pending and
                     self.lab.quiet.is_set() and not self.lab.stop.is_set(),'Monitor or owner paused')
                need(self.d['batch']==req['batch'] and self.d['count']==req['count'],'Turn budget changed')
                if not req['manual']:
                    need(self.d['limit']==16 and self.d['count']<self.d['limit'] and
                         self.d['provider']==req['provider'] and not self.finish.is_set()
                         and not self.cancel.is_set(),'No remaining automatic review turn')
                last=cycle.last_qualification()
                need(book.get(job['id'])==job and last['job']==job['id'] and last['state']=='failed' and
                     last['build']==cycle.selection(self.lab) and last['triage'] and
                     job.get('series','')==cycle.series_id(),'Diagnostic job changed')
                need(job['head']==head() and not read_claim(job['head']),'Handoff already consumed or changed')
                check_lab(self.lab.status())
                review=dict(limit=1,start='current',provider=req['provider'],models=req.get('models'),head=job['head'],batch=req['batch'],retry='')
                book.event('lab','Review reserved','One diagnostic turn for '+job['id']+'. No build or boot credit.',
                           review_job=job['id'],receipt=last['receipt'],provider=req['provider'])
                self._start(review,None,job)
            except Exception as err:
                # Keep the diagnostic for the next requested turn. Never retry an uncertain launch.
                msg='Review pending for '+job['id']+' · '+(str(err) or type(err).__name__)[:210]
                book.event('lab','Review deferred',msg,review_job=job['id'])
                if not self.d['active']:self.save(message=msg)

    def _start(self,args,permission,review=None):
        """Caller holds the controller lock. Only turn_resolve may allow one retry."""
        need(self.quiet.is_set() and not self.d['active'] and self.d['batch']==args['batch'],'This batch has already changed.')
        check_lab(self.lab.status())
        h=head()
        need(h==args['head'],'Ledger advanced. Inspect the new head and refresh before starting.')
        plan=run_control.plan(args)
        need(args['start'] in ('current','next'),'Choose a verified handoff')
        provider=args.get('provider','alternate')
        need(provider in ('alternate',*ACTORS),'Unknown handoff provider')
        prior=read_claim(h)
        if args['start']=='current' and prior:
            need(prior['phase'] in ('started','interrupted','rejected') and prior['tag']==args['retry'],
                 'This input was already attempted. Check its private record before retrying.')
        else:
            need(args['retry']=='','Stale retry request')
        args=dict(args,initial_event=self.lab.book.history(1)[0]['n'])
        for k in (ACTORS if provider=='alternate' else (provider,)):
            self.bins[k]=bool(client.locate(k))
            need(self.bins[k],'Missing '+k.title()+' client. Check the CLI paths in '+str(client.CONFIG))
        need(not unreal(),'Unreal is running')
        if not review and (cycle.read_current() or {}).get('result',{}).get('stage',0)<5:need(not cycle.kit.readiness(),'Builder needs '+', '.join(cycle.kit.readiness()))
        models=client.freeze(args.get('models'))
        self.cancel.clear()
        self.finish.clear()
        self.reason='Owner paused the lab'
        carry=bool(review and not review['review_request']['manual'])
        if carry:plan=dict(batch_size=self.d['limit'],limit=self.d['limit'],batches=1,qualify=False)
        if review:args=dict(args,review_job=review['id'])
        batch=self.d['batch'] if carry else secrets.token_hex(8)
        self.lab.book.event('owner','Batch accepted',provider+(f" · {plan['batches']} × {plan['batch_size']}" if plan['limit'] else " · Until stopped · 16-turn checkpoints")+(' · qualify at end' if plan['qualify'] else ''),**plan,batch=batch,models=models,series=cycle.series_id(),head=h)
        self.save(active=True,qualified_job=None,rollbacks=[],good=checkpoints.bookmark(self.lab) if not args['limit'] else None,initial_checked=False,checkpoint_at=0,checkpoint=None,extra=False,models=models,series=cycle.series_id(),verified=[],task='',job_id='',last_outcome='',phase='verifying',message='Checking the ledger and selected clients',actor='',started=now(),provider=provider,
                  review_job=args.get('review_job',''),**plan,
                  count=self.d['count'] if carry else 0,initial_build=cycle.selection(self.lab),
                  changes=self.d['changes'] if carry else 0,batch=batch,
                  attempt='',head=h,seq=0,stage=1)
        self.permission=permission
        self.issue=None
        if permission:
            try:
                self.lab.book.event('owner','Retry once',f"One turn for blocked build #{permission[0]}. HOLD.",
                                    head=h,row=permission[0],fingerprint=permission[1],batch=self.d['batch'],provider=provider)
            except Exception:
                self.permission=None
                self.save(active=False,phase='held',message='Retry could not be journaled. No model started.')
                raise
        self.quiet.clear()
        try:threading.Thread(target=self.run,args=(args,),name='foundry-turns',daemon=True).start()
        except BaseException:
            self.permission=None;self.quiet.set();self.save(active=False,phase='held',message='Could not start the handoff monitor')
            raise

    def interrupt(self,reason):
        self.reason=reason
        self.cancel.set()

    def guard(self,expected=None):
        if self.cancel.is_set() or self.lab.stop.is_set() or GUARD.exists():
            raise Halt(self.reason)
        check_lab(self.lab.status())
        if expected is not None:
            need(head()==expected,'The ledger moved during the turn. Local work saved without another append.')

    def wait_for_entry(self,row,min_n=0):
        until=time.monotonic()+GRACE
        while True:
            self.guard(row['hash'])
            e=journal_match(self.lab.book,row,min_n)
            if e:return e
            need(time.monotonic()<until,f"Ledger #{row['seq']} has no matching note in the verified journal. No turn started.")
            self.cancel.wait(.5)

    def inputs(self,args):
        h=args['head']
        rows=status_rows()
        need(rows[-1]['hash']==h or (args['start']=='next' and rows[-1]['prev']==h),'Ledger advanced before validation. Review the latest handoff.')
        min_n=0
        if args['start']=='next':
            prev=rows[-1] if rows[-1]['hash']==h else rows[-2]
            min_n=args['initial_event']
            self.save(phase='waiting',message='Waiting for a new ledger row and its matching journal note',seq=len(rows))
            while head()==h:
                self.guard()
                self.cancel.wait(1)
            rows=status_rows()
            row=rows[-1]
            need(row['prev']==h and row['seq']==prev['seq']+1,'More than one new row appeared. Check the handoff first.')
            if self.d['provider']=='alternate' and prev['actor'].lower() in ACTORS:
                need(row['actor']!=prev['actor'],'Two consecutive records have the same author. Check the handoff.')
        row=rows[-1]
        self.guard(row['hash'])
        reconcile.reconcile(self,rows)
        self.guard(row['hash'])
        for earlier in rows[self.series.get('row',0):-1]:
            if earlier.get('type')!='work' or earlier.get('actor')!=row['actor']:continue
            same=earlier['artifacts'][0]['sha256']==row['artifacts'][0]['sha256']
            shared=row['artifacts'][0]['source'].startswith('inbox/shared/')
            need(earlier['note'].strip()!=row['note'].strip() and not (same and shared),
                 'This handoff repeats a previous record. Inspect the ledger before spending a turn.')
        self.save(phase='matching',head=row['hash'],seq=row['seq'],message='Matching the latest journal entry to the ledger')
        return rows,self.wait_for_entry(row,min_n)

    def launch(self,fn,h,tag,entry,retry):
        with self.lock:
            self.guard(h)
            if self.finish.is_set():raise Halt('Stopped before the next turn')
            need(not unreal(),'Unreal started before launch')
            need(journal_match(self.lab.book,self.row)==entry,'The input journal changed before launch.')
            prior=read_claim(h)
            need(not prior or (prior['phase'] in ('started','rejected','interrupted') and prior['tag']==retry),'Input already claimed. Check run history.')
            claim(h,tag,'started',self.d['provider'])
            self.live_process=True
            self.save(phase='running',stage=2,attempt=tag,message='Reviewing the evidence and the preceding question')
            return fn()

    def step(self,rows,entry,retry):
        h=rows[-1]['hash'];reason=''
        for attempt in range(3):
            try:return self.propose(rows,entry,retry,reason)
            except InvalidProposal as exc:
                if attempt==2 or self.d.get('review_job'):raise
                self.guard(h)
                with self.lock:
                    retry=self.d['attempt'];prior=read_claim(h)
                    need(prior.get('tag')==retry and prior.get('phase')=='started','Attempt no longer retryable')
                    self.live_process=False
                    claim(h,retry,'rejected',self.d['provider'])
                    reason=str(exc)[:160]
                    atomic(DIR/'runs'/retry/'end.json',pack(dict(phase='rejected',message=reason,at=stamp()))+'\n')
                    message=f"Turn {self.d['count']+1} · retry {attempt+1}/2 · {reason}"
                    self.lab.book.event('lab','Proposal rejected',message,batch=self.d['batch'])
                    self.save(phase='checking',message=message)
                if self.finish.wait(2**attempt):raise Halt('Stopped before retry')
                self.guard(h)
                need(status_rows()==rows and journal_match(self.lab.book,rows[-1])==entry,'Changed input before retry')

    def propose(self,rows,entry,retry,reason):
        row=rows[-1];self.row=row
        need(admissible(row) or row['state']=='BLOCKED' or row['hash']==self.series.get('head'),'The previous check failed. Resolve it before continuing.')
        h=row['hash']
        provider=self.d['provider']
        actor=next_actor(provider,row['actor'].lower())
        tag=actor+'-'+h[:10]+'-'+secrets.token_hex(5)
        folder=DIR/'runs'/tag
        self.guard(h)
        context=fresh.view(rows,self.series)
        incoming=dict(entry,text=fresh.QUESTION) if len(rows)==self.series.get('row') else entry
        if not self.d.get('review_job'):cycle.preflight_retry(context,self.permission)
        need(shutil.disk_usage(STORE).free>128*1024**2,'Low disk space. Keep room for receipts before starting.')
        folder.mkdir(mode=0o700)
        self.save(phase='preparing',actor=actor,attempt=tag,seq=len(rows),head=h,stage=1,message='Selecting pinned evidence for '+actor.title())
        prompt,packet=make_packet(ROOT,context,incoming,actor,BUNDLE,self.d)
        if self.d.get('review_job'):
            problem=packet['cycle'].get('qualification_failure',{})
            need(problem.get('review_requested') and problem['job']==self.d['review_job'],
                 'The review evidence changed. No call made.')
            # Keep the review instruction outside the untrusted data packet. Retain the
            # original schema and the exact source excerpts checked by check_result.
            header,body=prompt.rsplit('\n',1)
            need(header.endswith(cycle.GUIDANCE),'Unexpected review prompt')
            prompt=(header[:-len(cycle.GUIDANCE)]+
                    'This is a single diagnostic review. The implementation action is finish or hold only. '+
                    packet['cycle']['assignment']+'\n'+body)
            need(len(prompt.encode())<=230000,'Diagnostic review exceeds packet limit')
        self.save(brief_status=packet.get('brief_status',''))
        if reason:
            correction='Previous proposal rejected. Correct this validation error: '+reason+'\n'
            if len((correction+prompt).encode())<=230000:prompt=correction+prompt
        try:result,model=client.agent_call(actor,folder,prompt,self.lab.caps,lambda:self.guard(h),self.cancel,
                                        lambda fn:self.launch(fn,h,tag,entry,retry),self.d.get('models'))
        except client.BadAnswer as exc:raise InvalidProposal('Malformed JSON response') from exc
        with self.lock:
            self.live_process=False
            self.save(phase='checking',stage=3,message='Checking citations against the original excerpts')
        from turn_packet import prepare_result
        prepared=prepare_result(result,packet)
        if prepared!=result:
            atomic(folder/'original-response.json',pack(result)+'\n')
            result=prepared
        atomic(folder/'response.json',pack(result)+'\n')
        evidence={}
        if actor=='codex':
            proof=client.codex_evidence(folder,self.d['models'][actor] or 'CLI default')
            need(proof['selected']==model,'Codex selection changed')
            evidence['model_evidence']=proof
        try:
            payload,cites=check_result(result,packet,actor,context,dict(at=stamp(),id=tag,model=model,provider=provider,
                                               batch=self.d['batch'],series=cycle.series_id(),requested=self.d['models'][actor] or 'CLI default',reported=model,**evidence,
                                               reset_chain=self.series.get('chain',''),
                                               input_event_chain=entry['chain'],prompt_sha256=digest(prompt.encode())))
            cycle.check_proposal(result,packet,context,cites)
        except ValueError as exc:raise InvalidProposal(str(exc)) from exc
        self.guard(h)
        need(status_rows()==rows and journal_match(self.lab.book,row)==entry,'Inputs changed before implementation.')
        outcome=cycle.implement(self,folder,result,packet,context,cites,payload)
        atomic(folder/'receipt.json',payload['receipt'])
        self.guard(h)
        need(status_rows()==rows and journal_match(self.lab.book,row)==entry,'Input moved before commit. The draft was saved locally.')
        with self.lock:
            self.guard(h)
            claim(h,tag,'recording',provider)
            self.save(phase='saving',stage=4,message='Recording the result and checking the Documents mirror')
        # No retries beyond this point. An interrupted ACK can still mean an append succeeded.
        ack=client.exchange('note',**payload)
        atomic(folder/'exchange.json',pack(ack)+'\n')
        need(ack.get('saved') is True and ack.get('verified') is True and ack.get('journal') is True,
             'Commit not fully acknowledged. Inspect ledger and journal. No automatic retry.')
        self.guard()
        new=status_rows()
        r=new[-1]
        need(new[:-1]==rows and ack.get('head')==r['hash'] and r['prev']==h and r['seq']==ack.get('entries')
             and r['type']=='work' and r['actor']==actor.title() and r['case']==payload['case'] and r['note']==payload['text']
             and r['state']==payload['state'] and r['artifacts'][0]['sha256']==digest(payload['receipt'].encode()),
             'New ledger record differs. Inspect it before proceeding.')
        e=journal_match(self.lab.book,r,entry['n'])
        need(e and e['n']==ack.get('event') and e['chain']==ack.get('chain'),'New journal entry differs. Check the recorded result.')
        rec=dict(tag=tag,cycle=outcome,at=stamp(),actor=actor,model=model,requested=self.d['models'][actor] or 'CLI default',provider=provider,seq=r['seq'],event=e['n'],chain=e['chain'],head=r['hash'],
                 case=r['case'],state=r['state'],text=r['note'],sources=cites,analysis=result['analysis'],receipt=r['artifacts'][0]['source'])
        reconcile.commit(self,new,e,rec,self.d['batch'])
        if reconcile.mirror_warning(ack):
            warning=f"Ledger #{r['seq']} verified and saved. Documents sync pending. Owner edits preserved. Check the mirror before continuing."
            self.save(incident=warning)
            raise ValueError(warning)
        return new,e

    def sweep_boundary(self,h):
        sweep=self.lab.sweep
        with self.lock:
            if not sweep.active():return
            need(self.d['active'] and not self.live_process,'Unsafe sweep boundary')
            before=cycle.selection(self.lab);identity=sweep.state['id']
            self.save(phase='sweep_wait',message='Yielded to local sweep '+identity)
            self.quiet.set()
        try:
            while sweep.active() and sweep.state['id']==identity:
                if self.finish.wait(.25) or self.cancel.is_set():raise Halt('Stopped at sweep boundary')
        finally:
            with self.lock:self.quiet.clear()
        if sweep.state['state']=='cancelled':raise Halt('Sweep cancelled. Resume turns explicitly')
        self.guard(h);need(before==cycle.selection(self.lab),'Selection changed during sweep')

    def run(self,args):
        phase='complete';message='Turn limit reached. Results saved.'
        try:
            rows,entry=self.inputs(args)
            self.guard()
            need(admissible(rows[-1]) or (args['start']=='current' and (rows[-1]['state']=='BLOCKED'
                 or rows[-1]['hash']==self.series.get('head'))),
                 'New work is blocked or failed. Inspect the saved evidence first.')
            if self.d['limit'] and self.d['limit']==self.d['count']:
                message=cycle.end_batch(self,rows)
                return
            if self.d['provider']=='alternate':client.preflight()
            else:client.preflight(self.d['provider'])
            retry=args['retry']
            while True:
                if self.finish.is_set():raise Halt('Stopped before the next turn')
                self.sweep_boundary(rows[-1]['hash'])
                if checkpoints.prepare(self,rows,entry):
                    phase=checkpoints.WAIT;message=self.d['message'];return
                cur=cycle.read_current()
                if not args.get('review_job') and (not cur or cur['result']['stage']<5):cycle.kit.preflight()
                if cur and cur['result']['stage']>=5 and not args.get('review_job'):
                    extra=self.d.get('extra',False)
                    candidates=cycle.expansion.queue(cur,rows)
                    sweep_version=run_control.sweep_stamp()
                    pending=candidates['eligible'] or run_control.queue(cur,rows)
                    if candidates['eligible']:cycle.kit.preflight()
                    work=work_state.build(cur,candidates,[] if candidates['eligible'] else pending,STORE,cycle.series_id(),
                                          work_state.inventory_of(run_control.metrics(cur)['configured']))
                    atomic(STATE.with_name('questions.json'),pack(dict(build=cur['id'],head=rows[-1]['hash'],pending=pending,candidates=candidates,work=work)))
                    if not pending:
                        # The state names the actual cause: evidence, dependencies, retry limit, infrastructure,
                        # an owner decision, or a genuinely exhausted frontier. The scheduling below is unchanged.
                        reason=work['headline']
                        self.lab.book.event('lab','Work exhausted' if work['state']=='frontier_exhausted' else work['label'],reason,batch=self.d['batch'],count=self.d['count'])
                        if self.d['limit']:
                            phase='incomplete';message=f"Incomplete · {self.d['count']}/{self.d['limit']} · "+reason
                            break
                        if checkpoints.prepare(self,rows,entry,True):
                            phase=checkpoints.WAIT;message=self.d['message'];return
                        self.save(phase='idle_work',stage=0,actor='',task='',message='Waiting for work · '+reason)
                        while not self.finish.wait(1):
                            self.sweep_boundary(rows[-1]['hash'])
                            self.guard()
                            if head()!=rows[-1]['hash']:
                                rows,entry=self.inputs(dict(head=rows[-1]['hash'],start='next',initial_event=entry['n']))
                                break
                            if run_control.sweep_stamp()!=sweep_version or self.d.get('extra')!=extra or cycle.selection(self.lab)!=cur['id']:break
                        continue
                    self.save(task=pending[0]['target']+' · '+pending[0].get('question','Convert and compare against compiled C'))
                else:self.save(task='Diagnostic review' if args.get('review_job') else cycle.STEPS[cur['result']['stage'] if cur else 0])
                rows,entry=self.step(rows,entry,retry)
                self.permission=None
                retry=''
                need(admissible(rows[-1]),self.d.get('incident') or 'Review the saved result before continuing.')
                if self.finish.is_set():raise Halt('Stopped after the verified handoff')
                if args.get('review_job'):
                    message='Diagnostic review recorded for '+args['review_job']+'. Qualification remains on hold.'
                    break
                if self.d['limit'] and self.d['count']==self.d['limit']:
                    self.sweep_boundary(rows[-1]['hash'])
                    self.guard(rows[-1]['hash'])
                    message=cycle.end_batch(self,rows)
                    break
                if self.d.get('batches',1)>1 and self.d['count']%self.d['batch_size']==0:
                    self.lab.book.event('lab','Batch verified',f"{self.d['count']//self.d['batch_size']}/{self.d['batches']} · {self.d['count']} verified",batch=self.d['batch'])
                self.save(phase='handoff',actor=next_actor(self.d['provider'],entry['actor']),message='Handoff verified. The next session will start shortly.')
                until=time.monotonic()+INTERVAL
                while time.monotonic()<until:
                    if self.finish.is_set():raise Halt('Stopped after the verified handoff')
                    self.guard(rows[-1]['hash'])
                    self.cancel.wait(.25)
                self.guard(rows[-1]['hash'])
                need(status_rows()==rows,'The ledger changed between turns.')
        except (reconcile.Pending,retry_guard.Repeat) as exc:
            phase='held';message=str(exc)
            if isinstance(exc,reconcile.Pending):
                self.issue=dict(exc.issue,head=self.d['head'])
            else:
                seq,_=exc.key
                self.issue=dict(action='retry',head=rows[-1]['hash'],row=seq,record=rows[seq-1]['hash'])
        except Halt as exc:
            phase='stopped';message=str(exc)+'. Completed work kept.'
        except Exception as exc:
            phase='held';message=(str(exc) or type(exc).__name__)[:350]
        finally:
            with self.lock:
                self.live_process=False
                self.permission=None
                try:
                    tag=self.d['attempt']
                    claim_data=read_claim(self.d['head'])
                    if tag and claim_data.get('tag')==tag and claim_data['phase']=='started':
                        claim(self.d['head'],tag,'interrupted' if phase=='stopped' else 'rejected',self.d['provider'])
                    if tag:atomic(DIR/'runs'/tag/'end.json',pack(dict(phase=phase,message=message,at=stamp()))+'\n')
                    if phase==checkpoints.WAIT and self.finish.is_set():phase='stopped';message='Checkpoint stopped'
                    self.save(active=False,phase=phase,message=message,actor='',stage=0)
                    if phase in ('held','incomplete','stopped') and self.d['limit']:
                        progress=f"{self.d['count']}/{self.d['limit']} verified"
                        if run_control.automatic(self.d):progress+=' · qualification not due yet' if self.d['count']<self.d['limit'] else ' · auto-qualification not confirmed'
                        self.lab.book.event('lab','Batch '+phase,progress+' · '+message[:180],batch=self.d['batch'])
                    elif phase=='complete' and self.d['limit'] and not self.d.get('review_job') and not run_control.automatic(self.d):
                        self.lab.book.event('lab','Batch complete',f"{self.d['count']} verified · manual qualification",batch=self.d['batch'])
                finally:self.quiet.set()
