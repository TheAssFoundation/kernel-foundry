"""Single turn research, bounded implementation, durable receipts, and batch policy."""
from pathlib import Path
import os, re, json, shutil, hashlib, secrets, time, traceback
from host import BASE,STORE,GUARD,atomic,sha,encode,plan,admission,resources,unreal
from turn_packet import need,pack,digest,NOTE_LIMIT,RECEIPT_LIMIT,research_every_turn
from journal import stamp,compact
import forge_build as kit
import run_control,expansion,work_state
import handoff,edit_rules,retry_guard,turn_evidence
from handoff import normalize,questions,repeat,previous_repeat

ROOT=kit.WORK
RUNS=STORE/'turns/runs'
CURRENT=ROOT/'current.json'
FLOOR=0
MATH=('int_pow','int_sqrt','num_digits')
CRC=('crc16','crc7_be')
STEPS={0:'native',3:'crc16',4:'crc7_be',5:'finish',6:'finish',7:'finish'}
FORMAT='foundry-cycle-1'
RELEASE='1.11.10'
GUIDANCE="""A failed qualification has no boot credit. A qualification_failure refers to a saved job. Repeated references to the same receipt are one observation. A guest capture failure cannot be fixed by editing a Rust helper. Do not re-debate it without new evidence. Continue the next independent implementation step if supported. The owner requests research followed by an implementation in the SAME turn.
Answer the previous question briefly using actual excerpts. Historical linked equivalence stays open without the exact old image. Prioritize fresh work on the diagnostic branch, independent of the old link investigation. Never spend another turn subdividing an old question. The overlap flag is advisory. Check the actual targets and flag false matches. Treat previous_review and cycle.failure as historical context only. Inspect the current pilot independently before proposing work. Only maintainers can change the pilot recipe, build flags, signatures, exports, BBP or parity candidate.rs. A blocked baseline cannot be fixed by an agent edit. If the staged inputs have changed, compare them against the previous stop before proposing the next recipe.
Return action, helper and body along with all other required fields. Read cycle.next, current tests and source files prefixed P. Use a source quote from a P file to justify the selected change. Pick a real eligible case (BUILDER, OBJCHECK, IMAGES or another relevant open case). Cite the concrete evidence and explain why the implementation addresses it. Do not claim that a proposed change ran. A separate controller applies and verifies it after your research, inside an isolated build.
Choose action equal to cycle.next when supported. For convert inspect cycle/conversion.json and cite its target and dependency. The controller alone selects and builds the next typed scalar recipe. No helper, body or commands. native means replace the old cp rule with the staged Rust-enabled Kbuild and build three matched arms. crc16 then crc7_be add the displayed implementations one at a time. Each recipe runs C comparisons, native compilation and link checks. Use edit only if cycle.editable_helpers lists the helper. Before a verified native build this list is empty. Only corrected math bodies or integrated CRC step bodies can be edited. The isqrt method is not available. Copy from corrected.rs for math or from the integrated CRC step. Return only the changed Rust body inside the existing function, up to 3000 characters. No comments (// or /* */), signature, enclosing braces or Markdown. Keep explanations in analysis. Use local integers, let, if and allowlisted integer methods. Loops are limited to one for over 0..N with literal N up to 128, or int_pow while exp != 0 ending with the exact statement `exp >>= 1;` and no other mutation of exp. No imports, macros, attributes, unsafe, new functions or external calls. For every non-edit action use empty strings for helper and body. Preserve INT_MIN parity=2 and corrected=11. For a serial assignment, review that individual recorded slot, including its results and limits. Historical evidence does not change the selected build. For cycle.assignment inspect the named target and question, cite cycle/check.json and select finish and REPORTED for that item only. The controller independently verifies the result. For unresolved prerequisites or missing evidence choose hold and BLOCKED or FAILED. Never invent edits to fill a budget. The question must advance the work, not rephrase a previous question. No approval or promotion."""

def directory(tag):
    need(re.fullmatch(r'(?:claude|codex)-[a-f0-9]{10}-[a-f0-9]{10}',tag),'Unexpected run name')
    path=RUNS/tag
    need(path.resolve()==path,'Redirected run folder')
    return path
def read_current():
    if not CURRENT.exists():return None
    c=kit.read(CURRENT)
    need(c['row']>FLOOR,'Selected build predates the reset.')
    need(c['id']==kit.hashval({k:v for k,v in c.items() if k!='id'}) and c['promotion']=='HOLD','Candidate summary changed')
    return c
def published(c):
    path=directory(c['tag'])
    rec=kit.read(path/'verified.json')
    need(rec['head']==c['ledger'] and rec['cycle']['result']==c['result'] and rec['cycle']['edits']==c['edits'],'Candidate receipt mismatch')
    return path
def validate(c,rows,archival=False):
    path=published(c)
    row=rows[c['row']-1]
    proof=kit.checked(path/'receipt.json')
    need(row['hash']==c['ledger'] and sha(proof)==row['artifacts'][0]['sha256'] and kit.read(proof)['cycle']==kit.read(path/'verified.json')['cycle'],'Build is not bound to this ledger')
    need(archival or c['result']['recipe']==kit.version(),'Candidate belongs to another builder revision')
    return path
def function(src,key):
    name='step' if key in CRC else key
    m=re.search(r'\bfn '+name+r'\s*\([^{}]*\)[^{]*\{',src)
    need(m,'Function not found')
    level=1
    for i in range(m.end(),len(src)):
        level+=(src[i]=='{')-(src[i]=='}')
        if not level:return m.end(),i
    raise ValueError('Unbalanced code')
def edit(src,key,body):
    edit_rules.check(body,key)
    a,b=function(src,key)
    need(re.sub(r'\s+','',src[a:b])!=re.sub(r'\s+','',body),'No-op edit')
    return src[:a]+'\n'+body.strip()+'\n'+src[b:]
def source(key):
    return key+'.rs' if key in CRC else 'corrected.rs'
def render(edits):
    files={f:(kit.PILOT/f).read_text() for f in ('corrected.rs','crc16.rs','crc7_be.rs')}
    for k,body in edits.items():
        need(k in MATH+CRC,'Unknown helper')
        files[source(k)]=edit(files[source(k)],k,body)
    return files
def preflight_retry(rows,permission=None):
    current=read_current()
    step=STEPS[current['result']['stage'] if current else 0]
    if step=='finish':return
    # A previous edit can change the next fixed stage's source hashes.
    kit.version()
    hashes=kit.pilot_hashes(kit.PILOT)
    for name,data in render(current['edits'] if current else {}).items():
        hashes[name]=digest(data.encode())
    retry_guard.compare(rows,dict(stage={'native':3,'crc16':4,'crc7_be':5}[step],action=step,helper='',
                        inputs=kit.hashval(hashes),environment=retry_guard.environment(),
                        previous=current['id'] if current else ''),permission)

def incident(packet,row,audit):
    """Use a receipt-bound log only. A historical incident never counts as a fresh result."""
    from turn_packet import ledger_receipt,PRIVATE
    doc=ledger_receipt(STORE/'KernelFoundryTesting',row)
    tag=doc['run']['id']
    folder=directory(tag)
    need(tag==audit.get('run',tag) and tag.startswith(row['actor'].lower()+'-'+row['prev'][:10]+'-'),'Wrong build log owner')
    desc=dict(row=row['seq'],run=tag,expected_sha256=audit.get('log',''),context_only=True,
              kind=audit.get('failure_kind','legacy'),log_status='not recorded')
    packet['cycle']['failure']=desc
    if not desc['expected_sha256']:return
    try:
        raw=kit.checked(folder/'build.log',33*1024**2).read_bytes()
    except (ValueError,OSError):
        desc['log_status']='unavailable'
        return
    if digest(raw)!=desc['expected_sha256']:
        desc['log_status']='digest mismatch, withheld'
        return
    text=raw.decode(errors='replace')
    desc['native_stop']=turn_evidence.native_stop(text)
    if PRIVATE.search(text) or any(x in text for x in ('/home/','/root/','/Users/')):
        desc['log_status']='private, withheld'
        return
    desc.update(log_status='verified',tail=text[-4000:],
                trial=next((s[:160] for s in reversed(text.splitlines()) if s.startswith('Trial ')),''))

def editable_helpers(build):
    stage=build.get('stage',0)
    return kit.HELPERS[:stage] if stage in (3,4,5) else []

def maintainer_note(packet,rows,pilot):
    # A successful link clears the live incident. Preserve the last relevant
    # maintainer explanation across that boundary for an already-upgraded lab.
    from turn_packet import ledger_receipt
    for row in reversed(rows):
        if row.get('state')!='BLOCKED':continue
        doc=ledger_receipt(STORE/'KernelFoundryTesting',row)
        if not doc or doc['cycle'].get('status')!='blocked':continue
        old=doc['cycle']
        if old.get('pilot_sha256',old.get('inputs'))==pilot:continue
        desc=packet['cycle'].get('failure')
        if not desc or desc['row']!=row['seq']:
            history={'cycle':{}}
            incident(history,row,old)
            desc=history['cycle']['failure']
        note=turn_evidence.release_note(row,old,pilot,desc)
        if note:
            packet['cycle']['maintainer_note']=note
            return

def annotate(packet,rows,info):
    c=read_current()
    pilot=kit.version()
    current=c['result'] if c else {}
    edits=c['edits'] if c else {}
    keys=render(edits)
    old=previous_repeat(packet['previous_handoff'],rows[:-1],rows[-1])
    step=STEPS[current.get('stage',0)]
    packet['cycle']=dict(next=step,pilot_sha256=pilot,editable_helpers=editable_helpers(current),release=RELEASE,previous_question_repeated=old or False,edits=list(edits),build=current,source_pin=kit.PIN,
                         prior_outcome=info.get('last_outcome',''),prior_incident=info.get('incident',''))
    failure=retry_guard.latest_failure(rows)
    if failure:
        seq,a=failure
        packet['cycle']['prior_incident']=f"Ledger #{seq} · {a['summary']} · inputs {a['inputs']}."
        incident(packet,rows[seq-1],a)
    maintainer_note(packet,rows,pilot)
    for name in ('bbp.rs','audit.py','foundry_gate.py','foundry_objcheck.rs'):
        keys[name]=(kit.PILOT/name).read_text()
    keys['Kbuild']=(kit.PILOT/'foundry/Kbuild').read_text()
    for name in ('native.sh','recipe.sh'):
        keys[name]=(kit.PILOT/name).read_text()
    keys['old-config.txt']='\n'.join(l for l in (kit.PILOT/'base.config').read_text().splitlines() if 'RUST' in l or 'CONFIG_CC_OPTIMIZE_' in l)
    keys['foundry/candidate.rs']=(kit.PILOT/'foundry/candidate.rs').read_text()
    # Always supply the original verifier lines, even across successful steps.
    raw=kit.checked(BASE/'src/forge_build.py',65536).read_bytes()
    verifier=raw.decode('utf-8')
    start=verifier.index('def evidence(')
    end=verifier.index('def check_output_sizes(',start)
    keys['forge_build.py']=verifier[start:end]
    if c:
        proof=verified_images(c,rows,for_packet=True)
        if current['stage']>=5 and not info.get('review_job'):
            candidates=expansion.queue(c,rows)
            if candidates['eligible']:
                item=candidates['eligible'][0]
                packet['cycle'].update(next='convert',conversion=item,editable_helpers=[])
                keys['conversion.json']=json.dumps(item,sort_keys=True,indent=2)
                keys['replacement.rs']=expansion.rust(item['target'])
            else:
                item=run_control.queue(c,rows)[0]
                packet['cycle'].update(assignment=item,editable_helpers=[])
                keys['check.json']=json.dumps(run_control.inspect(directory(c['tag'])/'out',item),sort_keys=True,indent=2)
        keys['build-receipts.json']=proof
        packet['cycle']['selected_evidence']=dict(row=c['row'],sha256=digest(proof.encode()),
            compiler_versions=json.loads(proof)['compiler_versions'],
            provenance='bound at build' if 'receipts_sha256' in current else 'rechecked now, versions absent from original row')
        keys['new-build.json']=json.dumps(current,indent=2,sort_keys=True)
        controls=kit.checked(directory(c['tag'])/'out/control.log',4096).read_text()
        need(controls.splitlines()==current['tests'],'Changed control log during packet preparation')
        keys['control.log']=controls
    # Only share bounded marker counts from a matching qualification. Never include raw logs.
    q=last_qualification()
    if info.get('rollbacks'):
        last=info['rollbacks'][-1]
        packet['cycle']['quarantined']={k:last[k] for k in ('job','failed','receipt','reason','base')}
    if q and q['state']=='failed' and q['build']==(c['id'] if c else packet.get('bundle')):
        packet['cycle']['qualification_failure']=dict(job=q['job'],completed=q['tests'],
            diagnosis=q.get('diagnosis',{}),observations=q.get('packet',{}).get('attempts',[]),receipt=q['receipt'],context_only=True,promotion='HOLD',
            attempts=q['attempt_count'], failure_kind=q['failure_kind'],triage=q['triage'],
            excluded=q['skipped'],review_requested=info.get('review_job')==q['job'])
        if info.get('review_job')==q['job']:
            packet['cycle'].update(next='finish',editable_helpers=[],assignment=(
                'This turn is solely a diagnostic review. Compare failed steps and arms in qualification_failure. '
                'Identify the earliest discrepancy and propose a falsifiable test. Cite a literal line from '
                'cycle/qualification-report.json. Use finish and REPORTED for a supported finding or hold if '
                'evidence is missing. No helper edits, builds or qualification credit.'))
            keys={k:v for k,v in keys.items() if k in ('new-build.json','control.log','build-receipts.json')}
        if q['triage']:
            brief=packet['cycle']['qualification_failure']
            keys['qualification-report.json']=json.dumps(dict(job=q['job'],receipt=q['receipt'],attempts=[
                {k:v for k,v in a.items() if k!='serial'} for a in q['triage']]),sort_keys=True,indent=2)
            if not brief['review_requested']:
                brief['triage']=brief['triage'][-2:]
    packet['cycle']['handoff_files']=['cycle/'+name for name in keys]
    for i,(name,txt) in enumerate(keys.items()):
        row=c['row'] if name in ('control.log','new-build.json','build-receipts.json') else 0
        part=name=='forge_build.py'
        first=verifier.count('\n',0,start)+1 if part else 1
        file_hash=digest(raw if part else txt.encode())
        if name=='foundry_objcheck.rs':
            # Send the exact relocation logic. Leave room for raw evidence and the research brief.
            offset=txt.index('    for (ri, rs) in obj.sections.iter().enumerate()',txt.index('fn function('))
            first=txt.count('\n',0,offset)+1
            txt=txt[offset:txt.index('fn json(s:',offset)]
            part=True
        packet['files']['P'+str(i+1)]=dict(file='cycle/'+name,sha256=file_hash,
            ledger=row,context_only=False,truncated=part,excerpts=[dict(first_line=first,text=txt)])
    return packet
def check_proposal(v,packet,rows,cites):
    cycle=packet['cycle']
    op,k,body=v['action'],v['helper'],v['body']
    need(all(type(x)==str for x in (op,k,body)),'Invalid implementation fields')
    need((op=='hold')==(v['state']!='REPORTED'),'A hold requires BLOCKED or FAILED')
    need(op in {cycle['next'],'edit','hold'},'Step out of sequence')
    if cycle.get('qualification_failure',{}).get('review_requested'):
        need(op in ('hold','finish'),'Diagnostic review cannot edit a helper or launch another build')
        if op=='finish':
            need(any(x['file']=='cycle/qualification-report.json' for x in cites),'Cite the actual qualification report')
    if cycle.get('conversion') and op!='hold':
        need(op=='convert' and k==body=='' and any(x['file']=='cycle/conversion.json' for x in cites),'Cite the fixed scalar recipe. No agent code allowed')
        return
    if isinstance(cycle.get('assignment'),dict) and op!='hold':
        need(op=='finish' and any(v['file']=='cycle/check.json' for v in cites),'Cite the assigned evidence check')
        return
    if op!='edit':need(k==body=='','Unexpected edit payload')
    else:
        need(k in editable_helpers(cycle['build']),'Only an integrated helper can be changed after selecting a verified native build')
        edit(render((read_current() or {}).get('edits',{}))[source(k)],k,body)
    if op!='hold':
        targets={'native':('old-config.txt','Kbuild','native.sh','recipe.sh','corrected.rs','foundry/candidate.rs','bbp.rs','audit.py','foundry_gate.py','foundry_objcheck.rs'),'crc16':('crc16.rs',),'crc7_be':('crc7_be.rs',),
                 'finish':('control.log','new-build.json','build-receipts.json','qualification-report.json'),'edit':(source(k),)}
        need(any(x['file'] in {'cycle/'+name for name in targets[op]} for x in cites),'No source citation for this implementation')
def enrich(payload,info):
    doc=json.loads(payload['receipt'])
    doc.update(format=FORMAT,scope='Research and controlled diagnostic implementation. No promotion or signoff.',cycle=info)
    payload['receipt']=pack(doc)
    label=info['summary']
    if 'agents_sha256' in info:
        label+='\nAGENTS.md SHA-256 '+info['agents_sha256']
        versions=info['compiler_versions']
        label+='\nToolchain ('+info['version_source']+')'
        if versions:label+=' · '+' · '.join(versions[k] for k in ('rustc','gcc','bindgen') if k in versions)
    # Bound the composed note for both supported Exchange editions.
    budget=NOTE_LIMIT-10-len(label)
    need(budget>390,'Oversize outcome')
    if len(payload['text'])>budget:
        payload['text']=payload['text'][:budget-390]+'…\n'+payload['text'][-370:]
    payload['text']+=' \n'+label
    need((len(payload['receipt'].encode()) if NOTE_LIMIT==1600 else len(payload['receipt']))<=RECEIPT_LIMIT and len(payload['text'])<=NOTE_LIMIT,'Receipt exceeds supported Exchange size')
def build_hint(kind,action):
    if kind=='receipt':return 'Controller receipt check failed after linking. Inspect failure.txt. No pilot change required'
    if kind=='unavailable':return 'Start again when resources are ready'
    if action=='native':return 'Native baseline blocked. Only a maintainer can change the pilot before the first build'
    return 'Inspect recipe and log before retrying'

def implement(relay,folder,v,packet,rows,cites,payload):
    check_proposal(v,packet,rows,cites)
    cur=read_current()
    edits=dict(cur['edits']) if cur else {}
    op=v['action']
    repeated=repeat(v['question'],rows,handoff.context(v['case'],op,cites))
    audit=dict(release=RELEASE,action=op,edits=edits,previous=cur['id'] if cur else '',question_overlap=repeated,at=stamp(),result=None)
    rules=packet['agents']
    need(rules['sha256']==digest(rules['text'].encode()),'Standing rules do not match the packet')
    audit.update(agents_sha256=rules['sha256'],agents_file=rules['file'],pilot_sha256=packet['cycle']['pilot_sha256'],
                 compiler_versions={},version_source='no build')
    if packet['cycle'].get('maintainer_note'):
        audit['maintainer_note']=packet['cycle']['maintainer_note']
    selected=packet['cycle'].get('selected_evidence')
    if selected:
        audit['selected_evidence']=selected
        if op in ('hold','finish'):
            audit.update(compiler_versions=selected['compiler_versions'],version_source='selected #'+str(selected['row']))
    if packet.get('research_brief'):
        audit['brief_sha256']=packet['research_brief']['sha256']
    if packet['cycle'].get('qualification_failure',{}).get('review_requested'):
        audit.update(summary='Diagnostic review · qualification still held',status='reviewed' if op=='finish' else 'held')
    elif op=='finish' and isinstance(packet['cycle'].get('assignment'),dict):
        item=packet['cycle']['assignment']
        if item.get('check')=='serial':
            # A sweep queued during a call can replace current.json. Recheck the
            # pinned prior receipt, never substitute the newly requested sweep.
            need(item['requires']==cur['id'] and packet['ledger']==rows[-1]['hash'],'Serial assignment changed')
        else:need(item==run_control.queue(cur,rows)[0],'Audit target changed')
        observed=run_control.inspect(directory(cur['tag'])/'out',item)
        audit.update(summary=item['target']+' · '+item['check']+' verified',status='reviewed',check=item,observation=observed['observed'])
    elif op in ('hold','finish'):
        audit.update(summary='No change · '+('pilot reviewed, stop here' if op=='finish' else 'evidence held'),status='reviewed' if op=='finish' else 'held')
    else:
        stage={'native':3,'crc16':4,'crc7_be':5}.get(op,packet['cycle']['build'].get('stage'))
        if op=='convert':
            selected=expansion.queue(cur,rows)['eligible']
            need(selected and selected[0]==packet['cycle']['conversion'],'Stale conversion')
            stage=selected[0]['stage'];audit.update(target=selected[0]['target'],conversion=selected[0])
        if op=='edit':edits[v['helper']]=v['body']
        recipe=folder/'pilot'
        need(audit['pilot_sha256']==kit.version(),'Pilot changed after the handoff')
        shutil.copytree(kit.PILOT,recipe,ignore=shutil.ignore_patterns('__pycache__'))
        for f,code in render(edits).items():atomic(recipe/f,code)
        if op=='convert':expansion.stage_recipe(recipe,stage);expansion.map_recipe(recipe)
        audit.update(status='pending',inputs=kit.hashval(kit.pilot_hashes(recipe)),stage=stage)
        audit.update(helper=v['helper'],environment=retry_guard.environment())
        try:retry_guard.compare(rows,audit,getattr(relay,"permission",None))
        except Exception as e:
            relay.save(incident=str(e))
            raise
        atomic(folder/'proposal.json',pack(audit))
        relay.save(phase='building',message='Compiling and checking the proposed implementation',stage=3)
        checking_receipt=False
        try:
            relay.guard(packet['ledger'])
            cached=expansion.reuse(folder,stage,cur) if op=='convert' else None
            if cached:
                audit['retained'],result=cached
                relay.guard(packet['ledger'])
            else:result=kit.execute(relay,folder,stage,packet['ledger'])
            need(result['recipe']==kit.version() and audit['inputs']==kit.hashval(kit.pilot_hashes(recipe)),'Source changed during build')
            if cur:
                prev=cur['result']
                if op=='convert':
                    need(result['compiled']==kit.HELPERS[:stage] and set(result['linked'])==set(prev['linked'])|{audit['target']},'Replacement set changed')
                    result['inventory']=expansion.census(folder/'out',result)
                need(result['config']==prev['config'] and result['flags']==prev['flags'] and
                     (result['images']['reference']==prev['images']['reference'] or (op=='convert' and stage==6 and result['probe']!=prev['probe'])), 'The toolchain or reference changed between turns')
                need(result['code']!=prev['code'] and result['images']['corrected']!=prev['images']['corrected'],'No change in executable helpers')
            checking_receipt=True
            summary=turn_evidence.summary(folder/'out',result)
            result['receipts_sha256']=digest(summary.encode())
            audit.update(compiler_versions=json.loads(summary)['compiler_versions'],version_source='built here')
            audit.update(result=result,status='linked',summary='Implementation · '+op+' · '+str(stage)+' linked helpers · two builds · '+result['images']['corrected'][:16]+' · qualification pending · HOLD')
        except Exception as error:
            relay.guard(packet['ledger'])
            why=str(error)[:310]
            log=folder/'build.log'
            early=isinstance(error,kit.Unavailable) or (not log.exists() and str(error) in retry_guard.EARLY)
            kind='receipt' if checking_receipt else ('unavailable' if early else 'build')
            hint=build_hint(kind,op)
            turn_evidence.failed_versions(folder,audit)
            label='Post-link receipt held' if checking_receipt else 'Build held'
            if checking_receipt:audit['verified_manifest']=result['manifest']
            audit.update(status='blocked',failure_kind=kind,summary=label+' · '+why,
                         log=sha(kit.checked(log)) if log.exists() else '',run=folder.name)
            relay.save(message=hint)
            atomic(folder/'failure.txt',traceback.format_exc())
            payload['state']='BLOCKED'
    if repeated:
        audit['summary']+=' · possible overlap with #'+str(repeated)
    enrich(payload,audit)
    atomic(folder/'outcome.json',pack(audit))
    return audit
def publish(audit,rec,batch):
    need(audit['status']=='linked','Ineligible implementation')
    r=audit['result']
    value=dict(tag=rec['tag'],row=rec['seq'],ledger=rec['head'],receipt=rec['receipt'],batch=batch,
               at=rec['at'],promotion='HOLD',edits=audit['edits'],result=r)
    value['id']=kit.hashval(value)
    atomic(CURRENT,pack(value))
    return value


def baseline(lab):
    # Reconcile the archive census with the existing linked-object report.
    proof=BASE/'proof'
    csv=__import__('csv')
    from collections import Counter
    counts=Counter()
    with (proof/'members.csv').open() as f:
        for entry in csv.DictReader(f):counts[entry['language']]+=1
    entries=kit.read(proof/'corrected/linked.json')['rust']
    names=[x['name'] for x in entries if x['name']!='kf_bbp']
    need(len(names)==len(set(names)) and set(names)==set(lab.coverage['rust']) and
         counts==lab.coverage['archives'] and sum(counts.values())==lab.coverage['members'],'Archived census and reported inputs disagree')
    return names
def selection(lab):
    c=read_current()
    return c['id'] if c else lab.bundle
def verified_images(c,rows,for_packet=False):
    if not c:return
    run=validate(c,rows)
    result=c['result']
    need(result['source']==kit.PIN,'Source pin drifted')
    check=kit.verify_build(run/'out',result['stage'])
    need(all(result[k]==v for k,v in check.items()) and sha(kit.checked(run/'build.log',32*1024**2))==result['log'],'Build evidence no longer matches the ledger')
    if result['stage']>5:
        import inventory
        need(sha(inventory.cache(inventory.identity(result)))==result['inventory'],'Frozen reference inventory changed')
    if for_packet or 'receipts_sha256' in result:
        return turn_evidence.summary(run/'out',result)
def job_plan(caps):
    need(caps['kvm'],'Direct KVM is unavailable. No fallback credit.')
    slots=plan('compare','kvm','candidate',caps)+plan('compare','kvm','corrected',caps)[1:]+plan('stress','kvm','corrected',caps)
    return slots
def qualification(relay,rows,expected,auto=False,request=None):
    # Run expensive reads outside the controller lock. A second admission check closes races.
    from turns import head,check_lab
    lab=relay.lab
    h=rows[-1]['hash']
    c=read_current()
    need(expected==(c['id'] if c else lab.bundle),'The selected build changed. Refresh before qualifying.')
    verified_images(c,rows)
    import checks
    reconciliation=checks.incremental(lab,c,rows)
    with relay.lock:
        check_lab(lab.status())
        need(not lab.pending and not lab.stop.is_set() and not unreal(),'Lab needs to be idle')
        need(selection(lab)==expected and head()==h,'Build or ledger changed. No job queued.')
        if auto:
            need(not relay.finish.is_set() and not relay.cancel.is_set() and c==read_current(),'Stopped or changed selection')
            if relay.d['limit']==0:
                import checkpoints
                need(relay.d['phase']==checkpoints.WAIT and relay.quiet.is_set(),'Relay has not yielded')
                checkpoints.validate(relay.d,c,rows)
            else:run_control.verify_batch(relay.d,c,rows,series_id())
            existing=auto_job(lab,relay.d)
            if existing:return existing['id']
        else:
            need(request and request['ticket']==relay.ticket() and request['batch']==relay.d['batch'],'Qualification request expired')
            need(relay.quiet.is_set() and not relay.d['active'],'Wait for handoff to finish')
        spec=c['result'] if c else lab.coverage
        rc=resources()
        slots=job_plan(rc)
        for slot in slots:admission(rc,slot)
        fresh=c is not None
        id=auto_id(relay.d) if auto else secrets.token_hex(6)
        job=dict(id=id,actor='owner',series=series_id(),kind='qualification',mode='kvm',target='corrected',created=stamp(),state='queued',
                 detail='Waiting for direct KVM',plan=slots,attempts=[],done=[],bundle=lab.bundle,head=h,
                 qualification=dict(build=expected,tag=c['tag'] if fresh else '',config=spec['config'],images=spec['images'],
                                    helpers=spec['linked'] if fresh else relay.original,automatic=auto,promotion='HOLD'))
        if auto:job['auto_batch']=relay.d['batch']
        if auto and not relay.d['limit']:job['checkpoint']=relay.d['checkpoint']
        job['turn_batch']=relay.d['batch']
        job['reconciliation']=reconciliation
        job['retry_policy']='per-slot-v1'
        requested=(request or {}).get('review_provider')
        if requested:
            import turn_worker
            client_models=turn_worker.freeze(request.get('models'))
            prior=last_qualification()
            need(prior.get('state')=='failed' and prior['build']==expected,'Selected failure changed')
        if requested:
            job['review_request']=dict(models=client_models,provider=requested or relay.d['provider'],batch=relay.d['batch'],
                                       count=relay.d['count'],manual=bool(requested))
        lab.book.event('owner','Qualification queued',(f"Automatic · {relay.d['count']} verified · {id}" if auto else 'Manual')+' · '+expected[:12]+' · HOLD',job,build=expected)
        return id
def auto_id(state):
    if state['limit']==0:return state['checkpoint']['id']
    return digest(pack([series_id(),state['batch'],'qualification']).encode())[:12]

def auto_job(lab,state):
    book=lab.book
    with book.lock:
        job_id=auto_id(state)
        row=book.db.execute('SELECT data FROM jobs WHERE id=?',(job_id,)).fetchone()
        if row:
            j=json.loads(row[0])
            need(j.get('auto_batch')==state['batch'] and j['series']==state['series']==series_id() and
                 j['head']==state['head'] and j['qualification']['build']==(state['verified'][-1]['build'] if state['verified'] else state['initial_build']),'Job binding mismatch')
            if not state['limit']:need(j.get('checkpoint')==state['checkpoint'],'Wrong window')
            return j

def auto_eligible(state,c,stopped=False):
    return run_control.eligible(state,c,series_id(),stopped)

def end_batch(relay,rows):
    state=relay.d
    if not run_control.automatic(state):return 'Saved. Qualification is available separately.'
    c=read_current()
    existing=auto_job(relay.lab,state)
    valid=dict(state,active=True) if existing else state
    need(auto_eligible(valid,c,not existing and (relay.finish.is_set() or relay.cancel.is_set())),'No eligible verified selection at the final turn')
    run_control.verify_batch(valid,c,rows,series_id())
    job=existing['id'] if existing else relay.qualify(dict(head=rows[-1]['hash'],batch=state['batch'],build=c['id']),automatic=True)
    relay.save(job_id=job)
    return 'Qualification '+job+' for build '+c['id'][:12]+'. See job status. Promotion held.'
def image_mount(job,slot,rec):
    # Direct guests only. Nested initramfs contains the legacy images and is never used here.
    spec=job['qualification']
    arm=slot['arm']
    need(slot['layer']=='kvm' and arm in kit.ARMS,'Unexpected qualification target')
    rec.update(build=spec['build'],kernel=spec['images'][arm],config=spec['config'])
    if not spec['tag']:
        base=kit.read(BASE/'proof/coverage.json')
        need(spec['build']==job['bundle'] and spec['images']==base['images'] and spec['config']==base['config'],'Baseline identity changed')
        return None
    if job.get('frozen'):
        import expansion
        folder=(expansion.retained(spec['build']) if spec.get('retained') else directory(spec['tag']))/'out'
        need(sha(kit.checked(folder/'manifest.json'))==spec['manifest'],'Frozen manifest changed')
        image=kit.checked(folder/'1'/arm/'image.bzImage')
        need(sha(image)==rec['kernel'],'Frozen kernel mismatch')
        return image
    c=read_current()
    need(c and c['id']==spec['build'] and c['tag']==spec['tag'] and c['result']['images']==spec['images'] and c['result']['config']==spec['config'],'Build changed during qualification')
    p=published(c)/'out/1'/arm/'image.bzImage'
    need(sha(kit.checked(p))==rec['kernel'],'Image changed since admission')
    return p
def verify_slot(job,rec,slot,text):
    spec=job['qualification']
    if spec['tag']:
        p=image_mount(job,slot,rec)
        need(p and len(re.findall(r'KF CRC16=65536 CRC7_BE=65536 CHECK=bb3d,ea PASS$',text.replace('\r',''),re.M))==1
             and text.count('KF CRC16=')==1,'CRC diagnostic missing, failed or repeated')
    import expansion
    if set(spec['helpers']).intersection(expansion.TARGETS):expansion.confirm_markers(text)
    need(rec['kernel']==spec['images'][slot['arm']],'Unexpected image')
def qualified_summary(job):
    need(not job.get('skipped') and not job.get('quarantine'),'Unresolved qualification failures')
    if job.get('retry_policy')=='per-slot-v1':
        need([a['step'] for a in job['attempts'] if a['status']=='verified']==[1,2,3,4],
             'Expected one verified attempt per qualification slot')
    results=job['done']
    spec=job['qualification']
    need(len(results)==4 and [x['arm'] for x in results]==['reference','candidate','corrected','corrected']
         and [x['width'] for x in results]==[2,2,11,11] and [x['rounds'] for x in results]==[2,2,2,8]
         and all(x['layer']=='kvm' and x['errors']==x['warnings']==0 and x['pi_places']==128 and x['build']==spec['build']
                 and x['image']==spec['images'][x['arm']] for x in results),'Incomplete qualification')
    need(len({r['digest'] for r in results})==1,'Qualification digest mismatch')
    import checks
    coverage=checks.replay(job)
    coverage['gaps']=job.get('reconciliation',{}).get('gaps',[])
    coverage['complete']=bool(coverage['direct']) and not any(coverage[k] for k in ('untested','errors','gaps'))
    return dict(build=spec['build'],helpers=coverage['direct'],coverage=coverage,images=spec['images'],config=spec['config'],
                crc=bool(spec['tag']),scope='Four diagnostic boots on direct KVM. No distro or endurance credit.',promotion='HOLD')
def series_id():
    return CURRENT.parent.name if FLOOR else ''
def retry_controls(job):
    return [dict(attempt=a['tag'],step=a['step'],control=a['start_control'])
            for a in job.get('attempts',[]) if 'start_control' in a]
def snapshot(lab,job):
    spec=job['qualification']
    need(job.get('series','')==series_id(),'Qualification belongs to another series')
    record=dict(job=job['id'],state=job['state'],build=spec['build'],tag=spec['tag'],automatic=spec['automatic'],
                tests=len(job['done']),at=stamp(),detail=job['detail'],helpers=spec['helpers'],promotion='HOLD')
    controls=retry_controls(job)
    if controls:record['retry_startup']=controls
    if job.get('failed_serial'):
        record['diagnosis']=job['failed_serial']
    # Keep all attempts, including interruptions, in addition to the original SQLite journal.
    if job["state"]=="failed":
        import packets
        record["packet"]=packets.packet(job)
    data=encode(job)+'\n'
    path=ROOT/'qualifications'
    path.mkdir(mode=0o700,exist_ok=True)
    need(path.resolve()==path,'Redirected qualification history')
    name=job['id']+'-'+digest(data.encode())+'.json'
    dest=path/name
    if not dest.exists():atomic(dest,data)
    need(sha(kit.checked(dest))==digest(data.encode()),'Qualification receipt mismatch')
    record['receipt']=name
    lab.book.event('lab','Qualification '+job['state'],('Automatic' if spec.get('automatic') else 'Manual')+' · '+job['id']+' · '+job['detail']+' · '+spec['build'][:12],qualification=record)
    atomic(CURRENT.with_name('last-qualification.json'),pack(record))
def last_qualification():
    last=CURRENT.with_name('last-qualification.json')
    q=kit.read(last) if last.exists() else {}
    if q:
        p=ROOT/'qualifications'/q['receipt']
        need(p.parent==ROOT/'qualifications' and p.name==q['receipt'] and p.name==q['job']+'-'+sha(kit.checked(p))+'.json','Qualification evidence changed')
        job=kit.read(p)
        need(job.get('series','')==series_id(),'Archived qualification cannot be selected')
        need(job['id']==q['job'] and job['state']==q['state'] and job['qualification']['build']==q['build'] and job['qualification']['helpers']==q['helpers'] and len(job['done'])==q['tests'],'Stale qualification receipt')
        if q['state']=='complete':
            coverage=qualified_summary(job)['coverage']
            q['coverage']={k:v for k,v in coverage.items() if k!='probes'}
        need(q.get('diagnosis')==job.get('failed_serial'),'Failed boot report changed')
        # Derive the view from the verified receipt. Old controllers could leave the
        # previous attempt's report in both files after a retry. Preserve those files.
        need(q['detail']==job['detail'],'Qualification detail changed')
        attempts=job.get('attempts',[])
        q['attempt_count']=len(attempts)
        q['triage']=job.get('triage',[])
        q['skipped']=job.get('skipped',[])
        if job['state'] in ('queued','running') and job.get('review_request'):
            q['review_provider']=job['review_request']['provider']
        last=attempts[-1] if attempts else {}
        if (not job.get('retry_policy') and job['state']=='failed' and last.get('status')=='failed'
                and last.get('sha256') and last.get('reason')=='Pi EULER expected once, got 0'):
            # Re-read the owner's actual 1.8 log on upgrade, without changing any receipt.
            import guest_recovery as gr
            try:
                report,_=gr.serial_report(last)
                q['triage']=[gr.describe(job,last,report,'Prior run excluded. Recheck the selected build.')]
            except (OSError,KeyError,ValueError,TypeError,RuntimeError,IndexError):
                q['triage']=[]
                q['recording_warning']='Previous serial unavailable or inconsistent. No diagnosis.'
        diagnosis=q.get('diagnosis')
        if diagnosis and not (last.get('status')=='failed' and last.get('sha256') and
                              last['sha256']==diagnosis.get('serial_sha256')):
            q.pop('diagnosis')
        if q['state']=='failed':
            # A raw error can include host details. Only share fixed categories.
            from guest_recovery import MISSING, NO_BOOT
            reason=last.get('reason')
            q['failure_kind']={MISSING:'missing Euler value', NO_BOOT:'missing guest start',
                               'Pi disagreement EULER':'Euler numeric disagreement'}.get(
                                  reason, 'other failure' if last.get('sha256') else 'no serial recording')
            if q['triage']:
                q['failure_kind']=q['triage'][-1]['kind']
        controls=retry_controls(job)
        need(q.get('retry_startup',[])==controls,'Retry probe report changed')
    return q

def public(relay):
    try:
        c=read_current()
        q=last_qualification()
        match=q and q['build']==selection(relay.lab)
        if c:
            import turns
            validate(c,turns.read_rows())
        # The last matching image's direct checks survive an unrelated pending batch.
        selected_direct=q['coverage']['direct'] if match and q['state']=='complete' else []
        if run_control.automatic(relay.d) and relay.d.get('verified') is not None:
            job=auto_job(relay.lab,relay.d) if relay.d['count']==relay.d['limit'] else None
            match=match and job and job['id']==q['job'] and job['state']=='complete'
        result=c['result'] if c else {}
        series=getattr(relay,'series',{})
        candidates=expansion.queue(c,turns.read_rows()) if c and result['stage']>=5 else dict(eligible=[],blocked=[],exhausted=0)
        work=None
        if c and result['stage']>=5:
            pending=run_control.queue(c,turns.read_rows());candidates['reviews']=len(pending)
            work=work_state.build(c,candidates,pending,STORE,series_id(),work_state.inventory_of(run_control.metrics(c)['configured']))
        return dict(candidates=candidates,work=work,**run_control.metrics(c),version=FORMAT,release=RELEASE,reset_after=series.get('row',0),
                    prior_recording=series.get('diagnosis',''),research_every_turn=research_every_turn(STORE/'KernelFoundryTesting'),selected=selection(relay.lab),base=relay.original,current=bool(c),row=c['row'] if c else 0,
                    images=(result or relay.lab.coverage)['images'],compiled=result.get('compiled',[]),linked=result.get('linked',[]),
                    config=(result or relay.lab.coverage)['config'],archives=(result or relay.lab.coverage)['archives'],
                    selected_direct=selected_direct,booted=selected_direct if match else [],qualification=q,
                    next='convert' if candidates['eligible'] else STEPS[result.get('stage',0)],missing=kit.readiness(),promotion='HOLD')
    except Exception as err:
        return dict(version=FORMAT,release=RELEASE,error=str(err)[:240],promotion='HOLD')


def pause_type(reason):
    if reason in ('Unreal detected','Unreal active at installation','Unreal started during resume'):return 'unreal'
    if reason=='Paused by owner':return 'owner'
    return 'recovery' if reason=='Recovered saved state' else 'fault'

def release_test():
    """Publish only bounded, local context. A rehearsal cannot select a build or count as a boot."""
    root=kit.HOME/'.local/state/foundry-checks'
    try:
        index=json.loads(kit.checked(root/'latest.json',512).read_bytes())
        if not re.fullmatch(r'stage5-[0-9]{10,20}\.json',index['name']):return None
        raw=kit.checked(root/index['name'],65536).read_bytes()
        if digest(raw)!=index['sha256']:return None
        doc=json.loads(raw)
        if (doc.get('pilot')!=turn_evidence.RECIPE_16 or doc.get('promotion')!='HOLD'
                or doc.get('stage')!=5 or doc.get('qualification_credit') is not False
                or doc.get('status') not in ('PASS','HOLD')):return None
        return dict(context_only=True,status=doc['status'],stage=5,report_sha256=index['sha256'],
                    pilot=doc['pilot'],qualification_credit=False,promotion='HOLD')
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError,RecursionError):
        return None

def progress(relay):
    """Small read-only summary for both lab clients. Omit work paths and client replies."""
    s=public(relay)
    test=release_test()
    if test:s['release_test']=test
    return {k:s[k] for k in ('pilot','configured','version','release','release_test','selected','row','base','current','compiled','linked','booted','selected_direct','candidates','next','missing','promotion','error') if k in s}

# Upgrade origin for exact rollback: Cycle 1.8.1
