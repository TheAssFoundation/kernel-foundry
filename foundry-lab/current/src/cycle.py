"""Single turn research, bounded implementation, durable receipts, and batch policy."""
from pathlib import Path
import os, re, json, shutil, hashlib, secrets, time, traceback
from host import BASE,STORE,GUARD,atomic,sha,encode,plan,admission,resources,unreal
from turn_packet import need,pack,digest
from journal import stamp,compact
import forge_build as kit

ROOT=kit.WORK
RUNS=STORE/'turns/runs'
CURRENT=ROOT/'current.json'
MATH=('int_pow','int_sqrt','num_digits')
CRC=('crc16','crc7_be')
STEPS={0:'native',3:'crc16',4:'crc7_be',5:'finish'}
FORMAT='foundry-cycle-1'
GUIDANCE="""The owner requests research followed by an implementation in the SAME turn.
Answer the previous question briefly using actual excerpts. Historical linked equivalence stays open without the exact old image. Prioritize fresh work on the diagnostic branch, independent of the old link investigation. Never spend another turn subdividing an old question. When previous_question_repeated is true, explicitly retire or park it.
Return action, helper and body along with all other required fields. Read cycle.next, current tests and source files prefixed P. Use a source quote from a P file to justify the selected change. Pick a real eligible case (BUILDER, OBJCHECK, IMAGES or another relevant open case). Cite the concrete evidence and explain why the implementation addresses it. Do not claim that a proposed change ran. A separate controller applies and verifies it after your research, inside an isolated build.
Choose action equal to cycle.next when supported. native means replace the old cp rule with the staged Rust-enabled Kbuild and build three matched arms. crc16 then crc7_be add the displayed implementations one at a time. Each recipe runs C comparisons, native compilation and link checks. For a specific proven logic fix use edit with helper int_pow, int_sqrt, num_digits (corrected arm only), crc16 or crc7_be (step function only, once included). Return only the full Rust body inside the existing function, up to 3000 characters. Only local integer operations, let, if, for, while, ranges and safe arithmetic methods. No imports, macros, attributes, unsafe, new functions or external calls. For every non-edit action use empty strings for helper and body. Preserve INT_MIN parity=2 and corrected=11. For a completed pilot with no further justified change select finish and REPORTED, check the last build independently, then stop. For unresolved prerequisites or missing evidence choose hold and BLOCKED or FAILED. Never invent edits to fill a budget. The question must advance the work, not rephrase a previous question. No approval or promotion."""
def normalize(q):
    # Specific equivalence classes, then token overlap. Every earlier question is eligible.
    s=q.casefold()
    if ('int_sqrt' in s or 'elf-1.log' in s) and ('reloc' in s or '32s' in s) and re.search(r'field|offset|range|seven|4.byte|four.byte|566',s):
        return {'sqrt-reloc-ranges'}
    if 'strtab' in s and '1851' in s:return {'string-gap-1851'}
    stop=set('what where how should could please can about with using which this that would from your will were other these claude codex does there their give then they check independently verify confirm exact same'.split())
    return {s for s in re.findall('[a-z0-9_]{3,}',s) if s not in stop}
def questions(row):
    text=row.get('note','')
    if '?' not in text:return []
    return [part.split('?',1)[0] for part in text.splitlines() if '?' in part]
def repeat(q,rows):
    left=normalize(q)
    if not left:return None
    for row in reversed(rows):
        for prior in questions(row):
            right=normalize(prior)
            if left==right or len(left&right)>=5 and len(left&right)/len(left|right)>=0.73:
                return row['seq']
    return None
def previous_repeat(note,rows):
    return next((hit for q in reversed(questions({'note':note})) if (hit:=repeat(q,rows))),None)
def directory(tag):
    need(re.fullmatch(r'(?:claude|codex)-[a-f0-9]{10}-[a-f0-9]{10}',tag),'Unexpected run name')
    path=RUNS/tag
    need(path.resolve()==path,'Redirected run folder')
    return path
def read_current():
    if not CURRENT.exists():return None
    c=kit.read(CURRENT)
    need(c['id']==kit.hashval({k:v for k,v in c.items() if k!='id'}) and c['promotion']=='HOLD','Candidate summary changed')
    return c
def published(c):
    path=directory(c['tag'])
    rec=kit.read(path/'verified.json')
    need(rec['head']==c['ledger'] and rec['cycle']['result']==c['result'] and rec['cycle']['edits']==c['edits'],'Candidate receipt mismatch')
    return path
def validate(c,rows):
    path=published(c)
    row=rows[c['row']-1]
    proof=kit.checked(path/'receipt.json')
    need(row['hash']==c['ledger'] and sha(proof)==row['artifacts'][0]['sha256'] and kit.read(proof)['cycle']==kit.read(path/'verified.json')['cycle'],'Build is not bound to this ledger')
    need(c['result']['recipe']==kit.version(),'Candidate belongs to another builder revision')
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
    need(type(body)==str and 0<len(body.strip())<=3000 and re.fullmatch(r'[a-zA-Z0-9_+\-*/%= &|^~<>(){};.,:\n\t!]+',body),'Unsupported edit text')
    need(not re.search(r'//|/\*|\*/|::(?!MIN\b|MAX\b|from\b)|!\s*[\({]|\b(?:unsafe|extern|static|fn|macro_rules|impl|use|mod|loop|trait|struct|enum|async|type|const|include|std|alloc|core|union|pub|crate|super|self|asm|dyn)\b',body),'Unsupported construct in helper')
    control={'if','while','in','for','return','else'}
    methods={'wrapping_mul','wrapping_add','wrapping_sub','wrapping_shl','wrapping_shr','unsigned_abs','wrapping_abs','max','min','isqrt','ilog10','leading_zeros','count_ones','trailing_zeros','rotate_left','rotate_right','from','saturating_add','saturating_sub','saturating_mul'}
    for f in re.findall(r'\b([a-zA-Z_]\w*)\s*\(',body):need(f in control|methods,'Unsupported function '+f)
    stack=[]
    for ch in body:
        if ch in '{(':stack.append(ch)
        if ch in '})':need(stack and stack.pop()==('{' if ch=='}' else '('),'Edit escaped function')
        need(len(stack)<30,'Excessive nesting')
    need(not stack,'Unbalanced edit')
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
def annotate(packet,rows,info):
    c=read_current()
    if c:validate(c,rows)
    current=c['result'] if c else {}
    edits=c['edits'] if c else {}
    keys=render(edits)
    old=previous_repeat(packet['previous_handoff'],rows[:-1])
    step=STEPS[current.get('stage',0)]
    packet['cycle']=dict(next=step,previous_question_repeated=old or False,edits=list(edits),build=current,source_pin=kit.PIN,
                         prior_outcome=info.get('last_outcome',''),prior_incident=info.get('incident',''))
    keys['Kbuild']=(kit.PILOT/'foundry/Kbuild').read_text()
    keys['native.sh']=(kit.PILOT/'native.sh').read_text()
    keys['old-config.txt']='\n'.join(l for l in (kit.PILOT/'base.config').read_text().splitlines() if 'RUST' in l)
    keys['candidate.rs']=(kit.PILOT/'foundry/candidate.rs').read_text()
    if c:
        keys['new-build.json']=json.dumps(current,indent=2,sort_keys=True)
        keys['control.log']=kit.checked(directory(c['tag'])/'out/control.log').read_text()
    for i,(name,txt) in enumerate(keys.items()):
        packet['files']['P'+str(i+1)]=dict(file='cycle/'+name,sha256=digest(txt.encode()),ledger=0,context_only=False,truncated=False,excerpts=[dict(first_line=1,text=txt)])
    return packet
def check_proposal(v,packet,rows,cites):
    cycle=packet['cycle']
    op,k,body=v['action'],v['helper'],v['body']
    need(all(type(x)==str for x in (op,k,body)),'Invalid implementation fields')
    need((op=='hold')==(v['state']!='REPORTED'),'A hold requires BLOCKED or FAILED')
    need(op in {cycle['next'],'edit','hold'},'Step out of sequence')
    if op!='edit':need(k==body=='','Unexpected edit payload')
    else:
        n=cycle['build'].get('stage',0)
        need(n and k in kit.HELPERS[:n],'Only an integrated helper can be changed')
        edit(render((read_current() or {}).get('edits',{}))[source(k)],k,body)
    if op!='hold':
        targets={'native':('old-config.txt','Kbuild','native.sh'),'crc16':('crc16.rs',),'crc7_be':('crc7_be.rs',),
                 'finish':('control.log','new-build.json'),'edit':(source(k),)}
        need(any(x['file'] in {'cycle/'+name for name in targets[op]} for x in cites),'No source citation for this implementation')
def enrich(payload,info):
    doc=json.loads(payload['receipt'])
    doc.update(format=FORMAT,scope='Research and controlled diagnostic implementation. No promotion or signoff.',cycle=info)
    payload['receipt']=pack(doc)
    label=info['summary']
    # Bound the composed note for both supported Exchange editions.
    budget=1590-len(label)
    need(budget>700,'Oversize outcome')
    if len(payload['text'])>budget:
        payload['text']=payload['text'][:budget-390]+'…\n'+payload['text'][-370:]
    payload['text']+=' \n'+label
    need(len(payload['receipt'])<=32768 and len(payload['receipt'].encode())<=32768 and len(payload['text'])<=1600,'Receipt exceeds supported Exchange size')
def implement(relay,folder,v,packet,rows,cites,payload):
    check_proposal(v,packet,rows,cites)
    cur=read_current()
    edits=dict(cur['edits']) if cur else {}
    op=v['action']
    repeated=repeat(v['question'],rows)
    audit=dict(action=op,edits=edits,previous=cur['id'] if cur else '',question_overlap=repeated,at=stamp(),result=None)
    if op in ('hold','finish'):
        audit.update(summary='No change · '+('pilot reviewed, stop here' if op=='finish' else 'evidence held'),status='reviewed' if op=='finish' else 'held')
    else:
        stage={'native':3,'crc16':4,'crc7_be':5}.get(op,packet['cycle']['build'].get('stage'))
        if op=='edit':edits[v['helper']]=v['body']
        recipe=folder/'pilot'
        kit.version()
        shutil.copytree(kit.PILOT,recipe,ignore=shutil.ignore_patterns('__pycache__'))
        for f,code in render(edits).items():atomic(recipe/f,code)
        audit.update(status='pending',inputs=kit.hashval(kit.pilot_hashes(recipe)),stage=stage)
        atomic(folder/'proposal.json',pack(audit))
        relay.save(phase='building',message='Compiling and checking the proposed implementation',stage=3)
        try:
            relay.guard(packet['ledger'])
            result=kit.execute(relay,folder,stage,packet['ledger'])
            need(result['recipe']==kit.version() and audit['inputs']==kit.hashval(kit.pilot_hashes(recipe)),'Source changed during build')
            if cur:
                prev=cur['result']
                need(result['config']==prev['config'] and result['flags']==prev['flags'] and result['images']['reference']==prev['images']['reference'],'The toolchain or reference changed between turns')
                need(result['code']!=prev['code'] and result['images']['corrected']!=prev['images']['corrected'],'No change in executable helpers')
            audit.update(result=result,status='linked',summary='Implementation · '+op+' · '+str(stage)+' linked helpers · two builds · '+result['images']['corrected'][:16]+' · qualification pending · HOLD')
        except Exception as error:
            relay.guard(packet['ledger'])
            why=str(error)[:310]
            log=folder/'build.log'
            audit.update(status='blocked',summary='Build held · '+why,log=sha(log) if log.exists() else '')
            atomic(folder/'failure.txt',traceback.format_exc())
            payload['state']='BLOCKED'
    if repeated:
        audit['summary']+=' · parked repeated question #'+str(repeated)
        payload['text']=payload['text'].rsplit('\n',1)[0]+'\nNext · Review the fresh build or the blocker. Leave the old identity question parked.'
    enrich(payload,audit)
    atomic(folder/'outcome.json',pack(audit))
    return audit
def publish(audit,rec,batch):
    need(audit['status']=='linked','Ineligible implementation')
    r=audit['result']
    value=dict(tag=rec['tag'],row=rec['seq'],ledger=rec['head'],receipt=rec['receipt'],batch=batch,
               at=stamp(),promotion='HOLD',edits=audit['edits'],result=r)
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
def verified_images(c,rows):
    if not c:return
    run=validate(c,rows)
    result=c['result']
    need(result['source']==kit.PIN,'Source pin drifted')
    check=kit.verify_build(run/'out',result['stage'])
    need(all(result[k]==v for k,v in check.items()) and sha(run/'build.log')==result['log'],'Build evidence no longer matches the ledger')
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
    with relay.lock:
        check_lab(lab.status())
        need(not lab.pending and not lab.stop.is_set() and not unreal(),'Lab needs to be idle')
        need(selection(lab)==expected and head()==h,'Build or ledger changed. No job queued.')
        if auto:
            need(c and c['batch']==relay.d['batch'] and relay.d['limit']==16 and not relay.finish.is_set() and not relay.cancel.is_set(),'Batch has changed')
            need(relay.d['active'] and relay.d['changes']>0,'No new linked work')
        else:
            need(request and request['ticket']==relay.ticket() and request['batch']==relay.d['batch'],'Qualification request expired')
            need(relay.quiet.is_set() and not relay.d['active'],'Wait for handoff to finish')
        spec=c['result'] if c else lab.coverage
        rc=resources()
        slots=job_plan(rc)
        for slot in slots:admission(rc,slot)
        fresh=c is not None
        id=secrets.token_hex(6)
        job=dict(id=id,actor='owner',kind='qualification',mode='kvm',target='corrected',created=stamp(),state='queued',
                 detail='Waiting for direct KVM',plan=slots,attempts=[],done=[],bundle=lab.bundle,head=h,
                 qualification=dict(build=expected,tag=c['tag'] if fresh else '',config=spec['config'],images=spec['images'],
                                    helpers=spec['linked'] if fresh else relay.original,automatic=auto,promotion='HOLD'))
        lab.book.event('owner','Qualification queued',('16-turn batch' if auto else 'Manual')+' · '+expected[:12]+' · HOLD',job,build=expected)
        return id
def auto_eligible(state,c,stopped=False):
    return bool(c and state.get('limit')==16 and not stopped and state.get('changes',0)>0 and state.get('batch')==c['batch']
                and state.get('initial_build')!=c['id'] and state.get('last_outcome') in ('linked','reviewed'))
def end_batch(relay,rows):
    state=relay.d
    c=read_current()
    if not auto_eligible(state,c,relay.finish.is_set() or relay.cancel.is_set()):
        return 'Saved. Qualification skipped. No new eligible build.' if state['limit']==16 else 'Saved. Qualification is available separately.'
    job=qualification(relay,rows,c['id'],True)
    return 'Queued qualification '+job+' for build '+c['id'][:12]+'. Promotion held.'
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
    need(rec['kernel']==spec['images'][slot['arm']],'Unexpected image')
def qualified_summary(job):
    results=job['done']
    spec=job['qualification']
    need(len(results)==4 and [x['arm'] for x in results]==['reference','candidate','corrected','corrected']
         and [x['width'] for x in results]==[2,2,11,11] and [x['rounds'] for x in results]==[2,2,2,8]
         and all(x['layer']=='kvm' and x['errors']==x['warnings']==0 and x['pi_places']==128 and x['build']==spec['build']
                 and x['image']==spec['images'][x['arm']] for x in results),'Incomplete qualification')
    need(len({r['digest'] for r in results})==1,'Qualification digest mismatch')
    return dict(build=spec['build'],helpers=spec['helpers'],images=spec['images'],config=spec['config'],
                crc=bool(spec['tag']),scope='Four diagnostic boots on direct KVM. No distro or endurance credit.',promotion='HOLD')
def snapshot(lab,job):
    spec=job['qualification']
    record=dict(job=job['id'],state=job['state'],build=spec['build'],tag=spec['tag'],automatic=spec['automatic'],
                tests=len(job['done']),at=stamp(),detail=job['detail'],helpers=spec['helpers'],promotion='HOLD')
    # Keep all attempts, including interruptions, in addition to the original SQLite journal.
    data=encode(job)+'\n'
    path=ROOT/'qualifications'
    path.mkdir(mode=0o700,exist_ok=True)
    need(path.resolve()==path,'Redirected qualification history')
    name=job['id']+'-'+digest(data.encode())+'.json'
    dest=path/name
    if not dest.exists():atomic(dest,data)
    need(sha(kit.checked(dest))==digest(data.encode()),'Qualification receipt mismatch')
    record['receipt']=name
    lab.book.event('lab','Qualification '+job['state'],job['detail']+' · '+spec['build'][:12],qualification=record)
    atomic(ROOT/'last-qualification.json',pack(record))
def public(relay):
    try:
        c=read_current()
        last=ROOT/'last-qualification.json'
        q=kit.read(last) if last.exists() else {}
        match=q and q['build']==selection(relay.lab)
        if q:
            p=ROOT/'qualifications'/q['receipt']
            need(p.parent==ROOT/'qualifications' and p.name==q['receipt'] and p.name==q['job']+'-'+sha(kit.checked(p))+'.json','Qualification evidence changed')
            job=kit.read(p)
            need(job['id']==q['job'] and job['state']==q['state'] and job['qualification']['build']==q['build'] and job['qualification']['helpers']==q['helpers'] and len(job['done'])==q['tests'],'Stale qualification receipt')
            if q['state']=='complete':qualified_summary(job)
        result=c['result'] if c else {}
        return dict(version=FORMAT,selected=selection(relay.lab),base=relay.original,current=bool(c),row=c['row'] if c else 0,
                    images=(result or relay.lab.coverage)['images'],compiled=result.get('compiled',[]),linked=result.get('linked',[]),
                    config=(result or relay.lab.coverage)['config'],archives=(result or relay.lab.coverage)['archives'],
                    booted=q['helpers'] if match and q['state']=='complete' else [],qualification=q,
                    next=STEPS[result.get('stage',0)],missing=kit.readiness(),promotion='HOLD')
    except Exception as err:
        return dict(version=FORMAT,error=str(err)[:240],promotion='HOLD')


def pause_type(reason):
    if reason in ('Unreal detected','Unreal active at installation','Unreal started during resume'):return 'unreal'
    if reason=='Paused by owner':return 'owner'
    return 'recovery' if reason=='Recovered saved state' else 'fault'

def progress(relay):
    """Small read-only summary for both lab clients. Omit work paths and client replies."""
    s=public(relay)
    return {k:s[k] for k in ('version','selected','row','base','current','compiled','linked','booted','next','missing','promotion','error') if k in s}
