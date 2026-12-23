"""Serial owner-only sweep. No client invocations or changes to the selected build."""
import json,re,secrets,time,threading
from pathlib import Path
import cycle,inventory,runner,checks,expansion,guest_clock
from host import BASE,STORE,atomic,sha,encode,resources,plan,demand,GUARD,unreal
from journal import stamp
from turn_packet import ledger_receipt,digest
ROOT=STORE/'sweeps'
ACTIVE=('waiting','queued','running','paused')
SUITES=('smoke','compare','stress','soak','timing')

def key(obj):return digest(encode(obj).encode())
def read(p):
    demand(p.resolve()==p,'Redirected sweep file')
    return json.loads(p.read_text())
def save(p,v):atomic(p,encode(v))

# One automatic sweep per selected build. The record is written before the start, so a refused or
# failed start uses the single try. Waiting states never use it, and the owner's pause always wins.
AUTO=ROOT/'auto.json'
AUTO_EVERY=30.0
def auto_decision(*,selected,series,recorded,bound,active,paused,opened,hits,kvm):
    """Return (action, reason). Only 'start' may consume the try; 'wait' and 'none' never do."""
    if not selected:return 'none','No selected build'
    if selected in recorded:return 'none','Automatic try already used for this build'
    if bound:return 'none','A finished sweep is already bound to this build'
    if active:return 'none','A sweep is already active'
    if paused:return 'wait','Lab paused. The automatic sweep waits and uses no try'
    if not opened:return 'wait','Controller not ready. The automatic sweep waits and uses no try'
    if hits:return 'wait','Unreal detected. The automatic sweep waits and uses no try'
    if not kvm:return 'wait','KVM unavailable. The automatic sweep waits and uses no try'
    return 'start','One automatic sweep for this build'

def object_proof(folder,v):
    # Replay both ELF mappings independently of the current selection.
    functions={}
    for name in v['linked']:
        functions[name]={arm:checks.linked_body(folder/'out',name,arm)['linked_sha256'] for arm in ('candidate','corrected')}
    result=dict(linked=functions,reader=v['objcheck'],compiler=v['reader']['rustc_sha256'],reference=v['images']['reference'])
    path=inventory.cache(inventory.identity(v))
    if v['stage']>5 and (folder/'cycle').is_dir():path=folder/'cycle'/path.name
    if path.is_file():
        digest=sha(path);demand(digest==v.get('inventory',digest),'Frozen census mismatch')
        data=read(path);inventory.credit(data,inventory.identity(v),v['linked'])
        demand(data['elf']==sha(folder/'out/1/reference/vmlinux'),'Census reference ELF mismatch')
        targets=data['targets']|expansion.identities(data)
        result.update(inventory=digest,originals={n:targets[n] for n in v['linked']},denominator=len(data['originals']))
    else:result['reason']='No matching frozen census'
    return result

PILOT_V1='a1ee678f40ac7a28e02fbfb27c87c5f32138be96fd21f6ff7331708fb8e7f8f9'

def historical(folder,audit,v,twins):
    # No archived code runs. Prove equality to an independently checked reader-era build.
    kit=cycle.kit
    demand(v['recipe']==audit['inputs']==kit.hashval(kit.pilot_hashes(folder/'pilot'))==PILOT_V1,'Historical pilot drift')
    demand(sha(kit.checked(folder/'build.log'))==v['log'],'Historical log drift')
    demand(v['manifest'] in twins,'Missing verified equivalent')
    other,verified=twins[v['manifest']]
    fields='stage config probe images members archives compiled linked code flags tests trials manifest'.split()
    demand(all(v[k]==verified[k] for k in fields),'Historical identity mismatch')
    # Compare both trial trees, including Kbuild commands, toolchain versions,
    # objects, relocations and ELFs. Disassembly text and compressed logs vary.
    files={}
    for path in sorted((other/'out').rglob('*')):
        if not path.is_file() or path.name.endswith(('.dis','.gz','.objcheck.json','.audit.json')) or path.name=='objcheck-compiler.json':continue
        rel=path.relative_to(other/'out');expected=sha(kit.checked(path))
        demand(sha(kit.checked(folder/'out'/rel))==expected,'Historical artifact mismatch '+rel.name)
        files[str(rel)]=expected
    demand('rustc.txt' in files and '1/corrected/vmlinux' in files,'Incomplete historical comparison')
    proof=object_proof(folder,dict(v,reader=verified['reader'],objcheck=verified['objcheck']))
    proof['historical']=dict(recipe=PILOT_V1,compared=len(files),digest=key(files),reader_origin=other.name,
                             scope='Independent equivalent-object check. Original builder had no reader receipt.')
    return proof

def inputs(lab):
    import turns
    rows=turns.read_rows();cur=cycle.read_current();caps=resources()
    builds={};issues=[];cases=[];twins={};older=[]
    for row in reversed(rows):
        if row['type']!='work':continue
        try:
            doc=ledger_receipt(turns.ROOT,row);audit=(doc or {}).get('cycle',{})
            if audit.get('status')!='linked':continue
            tag=doc['run']['id'];v=audit['result'];folder=cycle.directory(tag)
            demand(sha(cycle.kit.checked(folder/'receipt.json'))==row['artifacts'][0]['sha256'],'Receipt changed')
            demand(v['source']==cycle.kit.PIN,'Source revision mismatch')
            if v['recipe']==PILOT_V1:
                older.append((row['seq'],folder,audit,v));continue
            demand(v['recipe']==cycle.kit.version(),'Historical builder revision')
            ck=cycle.kit.verify_build(folder/'out',v['stage'])
            demand(all(v[k]==val for k,val in ck.items()),'Build mismatch')
            identity=key([v[k] for k in ('source','recipe','config','flags','probe','images','manifest','code')])
            proof=object_proof(folder,v)
            twins[v['manifest']]=(folder,ck)
            b=builds.setdefault(identity,dict(proof=proof,tag=tag,build=identity,config=v['config'],images=v['images'],helpers=v['linked'],rows=[],manifest=v['manifest']))
            b['rows'].append(row['seq'])
            if cur and tag==cur['tag']:b.update(tag=tag,build=cur['id'])
        except Exception as e:issues.append(dict(row=row['seq'],reason=str(e)[:140]))
    for seq,folder,audit,v in older:
        try:
            proof=historical(folder,audit,v,twins)
            identity=key([v[k] for k in ('source','recipe','config','flags','probe','images','manifest','code')])
            builds.setdefault(identity,dict(proof=proof,tag=folder.name,build=identity,config=v['config'],images=v['images'],
                                            helpers=v['linked'],rows=[],manifest=v['manifest']))['rows'].append(seq)
        except Exception as e:issues.append(dict(row=seq,reason=str(e)[:140]))
    for folder in sorted((STORE/'cycle/retained').glob('*')):
        if not re.fullmatch('[0-9a-f]{64}',folder.name):continue
        try:
            record=expansion.verify_retained(expansion.retained(folder.name),folder.name)
            record['proof']=object_proof(folder,read(folder/'validated.json')['result'])
            same=next((b for b in builds.values() if b['images']==record['images'] and b['config']==record['config'] and b['manifest']==record['manifest']),None)
            if same:same.setdefault('also_retained',[]).append(folder.name)
            else:builds[folder.name]=record
        except Exception as exc:issues.append(dict(row=folder.name,reason=str(exc)[:140]))
    builds[lab.bundle]=dict(tag='',build=lab.bundle,config=lab.coverage['config'],images=lab.coverage['images'],helpers=lab.original if hasattr(lab,'original') else lab.relay.original,rows=[])
    # The original bundle has its own reference and archived coverage contract.
    builds[lab.bundle]['proof']=dict(bundle=lab.bundle,reason='Original archive · separate reference census required')
    for ident,b in builds.items():
        for suite in ('qualification',*SUITES):
            for target in (['corrected'] if suite=='qualification' else ['candidate','corrected']):
                slots=cycle.job_plan(caps) if suite=='qualification' else plan(suite,'kvm',target,caps)
                cases.extend(dict(identity=ident,suite=suite,target=target,slot=slot) for slot in slots)
    census=inventory.cache(inventory.identity(cur['result'])) if cur else None
    if census and census.is_file():
        data=read(census);inventory.credit(data,inventory.identity(cur['result']),cur['result']['linked'])
    return dict(series=cycle.series_id(),head=rows[-1]['hash'],selection=cycle.selection(lab),builds=builds,cases=cases,issues=issues,
                inventory=sha(census) if census and census.is_file() else '',contract=checks.CONTRACT,bundle=lab.bundle,
                runtime=lab.running_digest,scopes=dict(direct=list(SUITES),nested='Embedded legacy image only. No frozen historical mount.',
                    tcg='No direct KVM credit. Frozen resolver requires KVM.',subsystems='No general subsystem runner in this standalone bundle',
                    modules='Excluded from linked reference',inline_only='No independent linked symbol'),history=[list(t) for t in lab.book.db.execute("select id,json_extract(data,'$.state') from jobs")])

def verify_result(p,n,a,seen):
    case=p['cases'][n];slot=case['slot'];spec=p['builds'][case['identity']]
    demand(a['case']==case and a['plan']==key(p) and a['step']==n+1 and a['slot']==slot,'Changed sweep input')
    tag=a['tag'];demand(re.fullmatch('[0-9a-f]{24}',tag) and tag not in seen,'Invalid or duplicate attempt');seen.add(tag)
    log=STORE/'logs'/(tag+'.log')
    if a.get('sha256'):demand(log.resolve()==log and sha(log)==a['sha256'],'Changed serial evidence')
    if a['state']=='failed':
        demand(a.get('error') or a.get('reason'),'Failed child missing diagnostic');return
    demand(a['state']=='verified' and a.get('sha256') and a['exit']==0 and not a.get('forced_stop'),'Incomplete child')
    raw=log.read_text(errors='replace');v=runner.validate(raw,slot,tag,a.get('limits'))
    if 'clock' in p:
        demand(a.get('clock')==p['clock'],'Clock contract changed')
        guest_clock.verify(p['clock'],raw)
    demand(a['result']==dict(v,build=spec['build'],image=spec['images'][slot['arm']]),'Changed result')
    demand(a['probes']==checks.probe_rows(spec,slot,a,raw),'Probe replay mismatch')

def summarize(p,results):
    summaries=[]
    for ident,b in p['builds'].items():
        arms={};failed=[];boots=0;timing={};seen=set()
        for a in results:
            case=a['case']
            if case['identity']!=ident:continue
            if a['state']!='verified':failed.append(a['step']);continue
            if case['suite']=='timing':timing.setdefault(case['target'],[]).append(a['result']['ns'])
            if case['suite']!='qualification':continue
            boots+=1
            for v in a['probes']:
                demand(v['id'] not in seen,'Duplicate probe');seen.add(v['id']);arms.setdefault(v['name'],set()).add(v['arm'])
        direct=sorted(n for n,v in arms.items() if {'candidate','corrected'}<=v)
        summaries.append(dict(build=b['build'],selected=b['build']==p['selection'],rows=b['rows'],boots=boots,direct=direct,
                              linked=b['helpers'],observed=sorted(arms),untested=sorted(set(b['helpers'])-set(direct)),failed_slots=failed,timing_ns=timing))
    return sorted(summaries,key=lambda b:not b['selected'])

class Sweep:
    def __init__(self,lab):
        self.lab=lab;ROOT.mkdir(mode=0o700,exist_ok=True);demand(ROOT.resolve()==ROOT,'Unsafe sweep folder')
        self.index=ROOT/'current.json';self.stop=threading.Event();self.state=read(self.index) if self.index.exists() else {}
        self.running=False;self.cache=None
        if self.active():self.update(state='paused',reason='Restart · verify and resume explicitly')
    def active(self):return self.state.get('state') in ACTIVE
    def folder(self):
        i=self.state['id'];demand(re.fullmatch('[a-f0-9]{12}',i),'Bad sweep ID');p=ROOT/i;demand(p.resolve()==p,'Unsafe folder');return p
    def update(self,**kw):
        with self.lab.lock:
            state=dict(self.state,**kw,updated=stamp());save(self.folder()/'status.json',state);save(self.index,state);self.state=state
    def report(self,ident):
        demand(re.fullmatch('[a-f0-9]{12}',ident),'Bad sweep ID');d=ROOT/ident;s=read(d/'status.json');p=read(d/'plan.json') if (d/'plan.json').exists() else {}
        if p:demand(key(p)==s['digest'],'Plan changed')
        results=[];seen=set()
        for n in range(s['finished']):
            rec=read(d/f'{n}.json');verify_result(p,n,rec,seen);rec.pop('command',None);results.append(rec)
        retries=[]
        for rec in results:
            tag=rec.get('retry_of')
            if not tag:continue
            demand(re.fullmatch('[a-f0-9]{24}',tag),'Bad retry identity')
            prior=read(d/(tag+'.json'));demand(prior['tag']==tag and prior['state']=='failed','Wrong retry record')
            verify_result(p,rec['step']-1,prior,seen);prior.pop('command',None);retries.append(prior)
        functions=[];builds=summarize(p,results) if p else []
        if p.get('inventory'):
            census=d/'inventory.json';demand(sha(census)==p['inventory'],'Inventory changed')
            inv=read(census);targets=inv['targets']|expansion.identities(inv)
            passed={tuple(targets[n]) for b in builds if b['selected'] for n in b['direct'] if n in targets}
            functions=[[*row,'direct' if tuple(row) in passed else 'untested · needs targeted probe'] for row in inv['originals']]
        changes={};old=s.get('previous')
        if old and re.fullmatch('[a-f0-9]{12}',old):
            folder=ROOT/old;prev=read(folder/'status.json')
            if prev.get('digest'):
                plan=read(folder/'plan.json');demand(key(plan)==prev['digest'],'Prior plan changed')
                prior=[];seen=set()
                for n in range(prev['finished']):
                    rec=read(folder/f'{n}.json');verify_result(plan,n,rec,seen);prior.append(rec)
                prior={b['build']:b for b in summarize(plan,prior)}
                for item in builds:
                    b=item['build'];new=set(item['direct']);before=set(prior.get(b,{}).get('direct',[]))
                    changes[b]=dict(newly_checked=sorted(new-before),missing_now=sorted(before-new),prior_failures=prior.get(b,{}).get('failed_slots',[]))
        return dict(status=s,plan=p,results=results,retries=retries,functions=functions,builds=builds,changes=changes,
                    separate_gates=['168-hour endurance · no credit','Final review · HOLD','Hardware comparisons · pending'])
    def command(self,op,args):
        with self.lab.lock:
            if op=='start':
                if self.running or self.active() or args.get('previous','')!=self.state.get('id',''):return self.state
                demand(self.lab.ready() and self.lab.caps['kvm'],'Wait for open lab and direct KVM')
                wait=bool(not self.lab.relay.quiet.is_set() or self.lab.book.jobs(True) or self.lab.busy)
                i=secrets.token_hex(6);(ROOT/i).mkdir(mode=0o700);self.state=dict(id=i,started=stamp(),finished=0,total=0,failed=0,provider_calls=0)
                self.stop.clear();self.cache=None;self.update(state='waiting' if wait else 'queued',deferred=wait,reason='Waiting for a safe handoff or guest boundary' if wait else 'Freezing artifacts',previous=args.get('previous',''))
            else:
                demand(self.active() and args.get('id')==self.state['id'],'Stale sweep')
                if op=='resume':
                    demand(self.state['state']=='paused' and not self.running and self.lab.ready(),'Resume the lab first')
                    self.stop.clear();self.cache=None;self.update(state='waiting' if self.state.get('deferred') else 'queued',reason='Rechecking evidence')
                else:
                    demand(op in ('pause','cancel'),'Unknown sweep action');self.stop.set();self.update(state='paused' if op=='pause' else 'cancelled',reason='Owner request')
            return self.state
    def automatic(self):
        """Start the one automatic sweep for the selected build when the lab is idle. Rate-limited."""
        import time,work_state
        now=time.monotonic()
        if now<getattr(self,'next_auto',0):return None
        self.next_auto=now+AUTO_EVERY
        lab=self.lab
        cur=cycle.read_current()
        selected=cur['id'] if cur and cur['result']['stage']>=5 else ''
        series=cycle.series_id()
        recorded=read(AUTO) if AUTO.exists() else {}
        latest=work_state.sweep_facts(STORE,selected,series)['latest'] or {}
        bound=bool(selected and latest.get('selection')==selected and latest.get('series')==series
                   and latest.get('state') in ('complete','incomplete','failed') and latest.get('total',0)>0
                   and latest.get('finished')==latest.get('total'))
        action,reason=auto_decision(selected=selected,series=series,recorded=recorded,bound=bound,active=self.active(),
                                    paused=GUARD.exists(),opened=lab.ready(),hits=unreal(),kvm=bool(lab.caps.get('kvm')))
        if action!='start':return action,reason
        before=self.state.get('id','')
        recorded[selected]=dict(series=series,at=stamp(),state='attempted',previous=before)
        save(AUTO,recorded)
        try:
            after=self.command('start',dict(previous=before))
            outcome='started '+after['id'] if after.get('id')!=before else 'not started: '+str(after.get('reason',''))[:120]
        except Exception as err:
            outcome='refused: '+str(err)[:160]
        recorded[selected]['state']=outcome
        save(AUTO,recorded)
        lab.book.event('lab','Automatic sweep',outcome,build=selected,series=series)
        return action,outcome
    def tick(self):
        lab=self.lab
        with lab.lock:
            if not self.active():return False
            if self.stop.is_set() and self.state['state']!='paused':self.update(state='paused',reason='Lab paused')
            if self.state.get('deferred'):
                if not lab.relay.quiet.is_set() or lab.book.jobs(True) or lab.busy:return False
                if self.state['state']=='waiting':self.update(state='queued',deferred=False,reason='Freezing artifacts')
            if self.state['state']=='paused' or lab.phase!='open' or not lab.ledger_ok or lab.pending or not lab.relay.quiet.is_set():return True
            self.running=True;lab.quiet.clear()
        try:self.step()
        except runner.Interrupted:
            with lab.lock:
                if self.state['state'] in ('queued','running'):
                    self.update(state='paused',reason='Unreal active' if unreal() else 'Interrupted')
        except Exception as e:
            with lab.lock:
                if self.active():self.update(state='paused',reason=str(e)[:160])
        finally:
            with lab.lock:self.running=False;lab.quiet.set()
        return True
    def step(self):
        import turns
        lab=self.lab;d=self.folder();file=d/'plan.json'
        if self.cache is None:
            if self.state.get('digest'):
                p=read(file);demand(key(p)==self.state['digest'] and p['runtime']==lab.running_digest,'Plan or runtime changed')
                seen=set()
                for n in range(self.state['finished']):verify_result(p,n,read(d/f'{n}.json'),seen)
            else:
                p=inputs(lab)
                if p.get('bundle'):p['clock']=guest_clock.prepare(d)
                if p['inventory']:
                    src=inventory.cache(inventory.identity(cycle.read_current()['result']))
                    atomic(d/'inventory.json',src.read_text());demand(sha(d/'inventory.json')==p['inventory'],'Inventory changed')
                demand(p['cases'],'Empty plan');save(file,p);self.update(total=len(p['cases']),digest=key(p),gaps=len(p['issues']))
            self.cache=p
        p=self.cache
        demand(p['selection']==cycle.selection(lab) and p['series']==cycle.series_id() and p['head']==turns.head(),'Selection or ledger changed')
        if self.stop.is_set() or lab.stop.is_set() or GUARD.exists() or unreal():raise runner.Interrupted()
        n=self.state['finished']
        if n==len(p['cases']):
            with lab.lock:
                if not self.stop.is_set() and self.active():
                    self.update(state='failed' if self.state['failed'] else 'incomplete',reason='Sweep passed. Kernel coverage and release gates still open')
            return
        case=p['cases'][n];spec=p['builds'][case['identity']];slot=case['slot'];tag=secrets.token_hex(12)
        from host import admission
        admission(resources(),slot)
        job=dict(kind='qualification',frozen=True,bundle=lab.bundle,qualification=spec,attempts=[],retry_policy='per-slot-v1')
        if 'clock' in p:job.update(clock=p['clock'],clock_dir=d)
        retry=self.state.get('retry')
        if retry:
            prev=read(d/(retry+'.json'));demand(prev['step']==n+1 and prev['case']==case and prev['plan']==self.state['digest'],'Retry inputs changed')
            job.update(replay_of=retry,attempts=[dict(prev,status='failed')])
        repeat=False
        rec=dict(case=case,slot=slot,tag=tag,step=n+1,plan=self.state['digest'],start=stamp())
        with lab.lock:
            if self.stop.is_set():raise runner.Interrupted()
            self.update(state='running',reason=case['suite']+' · '+slot['arm'],attempt=tag)
            marker=STORE/'logs'/(tag+'.live');atomic(marker,self.state['id']);lab.pending.add(tag)
        try:
            rec['result']=runner.execute(slot,tag,self.stop,lab.progress,rec,job)
            raw=(STORE/'logs'/(tag+'.log')).read_text(errors='replace');rec['probes']=checks.probe_rows(spec,slot,rec,raw);rec['state']='verified'
        except runner.Interrupted:
            rec['state']='interrupted';raise
        except Exception as e:
            rec.update(state='failed',reason=str(e)[:180],error=str(e)[:180])
            if rec.get('sha256'):
                import guest_recovery
                diagnosis,replay=guest_recovery.serial_report(rec);rec['diagnosis']=diagnosis
                repeat=bool(replay and not retry and not diagnosis['conflicts'] and not diagnosis['diagnostics'] and (not spec['tag'] or diagnosis['hits']['crc']==diagnosis['hits']['crc_ok']==1))
        finally:
            rec['end']=stamp();save(d/(tag+'.json'),rec)
            if 'command' in rec:runner.halt(tag)
            marker.unlink(missing_ok=True);lab.pending.discard(tag)
        with lab.lock:
            if repeat:
                self.update(retry=tag,reason='Incomplete recording · retry once');return
            if retry:rec['retry_of']=retry
            save(d/f'{n}.json',rec);self.update(retry='',finished=n+1,failed=self.state['failed']+int(rec['state']=='failed'))
