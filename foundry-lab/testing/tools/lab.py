#!/usr/bin/env python3
"""Use the installed Foundry Lab adapter. No service edits, direct agent endpoints or shell jobs."""
import os,sys,time,subprocess,json,hashlib,re,shutil,zipfile,io,traceback
from pathlib import Path
from check import BUNDLE,ARCHIVE,read,sha,serial,need,oracle
import track as t
P=t.P
HOME=Path.home()
BASE=HOME/'.local/share/foundry-lab'
BRIDGE=BASE/'src/bridge.py'
GUARD=HOME/'.local/state/foundry-lab/paused'
LAB_HASH={'bridge.py':'f8de969f4617627b9a06dab6fb2e6930806fa387d63178da2ca4da073e8411eb','host.py':'eefb63b3b85a68a1ea45357e9d0670dc4041c10b011ce11ce146be630fc554e1'}
TARGETS=('candidate','corrected')
def pretty(obj):return (json.dumps(obj,indent=2,ensure_ascii=True,sort_keys=True)+'\n').encode()
def save(name,raw):return str(t.newfile(name,raw).relative_to(P))
def event(case,state,note,data,files=()):
    raw=pretty(data)
    p=save('local/events/'+sha(raw)+'.json',raw)
    paths=[p]+list(files)
    with t.lock():
        rows=t.rows_checked()
        old=t.latest(rows).get(case,{})
        if old.get('note')==note and old.get('state')==state and old['artifacts'][0]['source']==p:return
        t.add(rows,case,state,'collector',note,paths)
def census():
    # Only handoff text under this testing folder. No traversal into project worktrees.
    master=HOME/'Documents/KernelFoundryTesting'
    visible=[];copies=[]
    need(master.is_dir() and master.resolve()==master,'Missing or redirected owner copy')
    ignored={'vault','history','records','local','tools','inbox','reviews','completed','KFT-738','__pycache__'}
    for root,dirs,files in os.walk(master,followlinks=False):
        base=Path(root)
        dirs[:]=[x for x in dirs if x not in ignored and not x.startswith('.') and not (base/x).is_symlink()]
        for name in sorted(files):
            f=base/name
            if name.startswith('.') or f.is_symlink() or not f.is_file():continue
            if f.parent==master and name in ('AGENTS.md','CLAUDE.md','FILETREE.md','README.md',t.HAND):continue
            if f.suffix.lower() not in ('.md','.markdown','.txt','.rst','.pdf','.docx','.odt','.zip'):continue
            if not any(word in name.lower() for word in ('handoff','brief','kernel_foundry','kernelfoundry','kernel-foundry')):continue
            if f.suffix.lower() not in ('.md','.markdown','.txt','.rst') and 'handoff' not in name.lower() and 'brief' not in name.lower():continue
            if name.startswith('KFT-RETURN-') or name in ('KernelFoundry-Ledger.md','KernelFoundryTesting.zip'):continue
            if f.parent==master and name in ('AGENTS.md','FILETREE.md','README.md'):continue
            size=f.stat().st_size
            e={'name':str(f.relative_to(master)),'bytes':size}
            if size<=16*1024**2:
                b=f.read_bytes();e['sha256']=sha(b)
                if b and e['sha256']==t.digest(P/'records/intake/extended-original.txt'):copies.append(save('local/prior/'+e['sha256'],b))
            else:e['pending']='Large file left in place'
            visible.append(e)
    visible.sort(key=lambda a:a['name'])
    event('SCAN','DONE',f'Local inventory captured. {len(visible)} possible prior files. Crosswalk requires review.',{'prior':visible},sorted(set(copies)))
    expected=t.digest(P/'records/intake/extended-original.txt')
    found=[e for e in visible if e.get('sha256')==expected]
    event('PRIOR','DONE' if found else 'BLOCKED','Original extended handoff matches the supplied bytes.' if found else 'Original handoff missing or changed. Compare both versions before credit.',{'expected':expected,'matches':found})
    out=HOME/'projects/kernel-foundry/out/three-symbol-7.3.8/candidate/candidate.o'
    meta={'expected':ARCHIVE,'object':'candidate.o','available':out.is_file() and not out.is_symlink(),
          'host_tools':{x:bool(shutil.which(x)) for x in ['podman','debootstrap','mmdebstrap','pacstrap','dnf']}}
    if meta['available'] and out.stat().st_size<64*1024*1024:meta['observed']=t.digest(out)
    match=meta.get('observed')==ARCHIVE
    event('ORIGINAL','DONE' if match else 'BLOCKED','Archived candidate.o matches the pin.' if match else 'Original object missing, outside size cap or mismatched. Keep production provenance open.',meta)
    print('Prior handoff candidates',len(visible),'· archived object',('matches' if match else 'unconfirmed'),flush=True)
def rpc(name,args=None):
    need(name in ('status','submit','evidence','note') and not GUARD.exists(),'Lab paused. Resume only through your dashboard.')
    for f,h in LAB_HASH.items():
        p=BASE/'src'/f
        need(p.is_file() and not p.is_symlink() and t.digest(p)==h,'Installed Foundry Lab adapter is missing or changed. Check its version.')
    calls=[{'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-06-18','clientInfo':{'name':'kf738-local','version':'1'},'capabilities':{}}},
           {'jsonrpc':'2.0','method':'notifications/initialized'},
           {'jsonrpc':'2.0','id':2,'method':'tools/call','params':{'name':name,'arguments':args or {}}}]
    p=subprocess.run(['/usr/bin/python3','-E','-s','-B',str(BRIDGE),'lab'],cwd=BASE,input=b''.join(t.canon(c)+b'\n' for c in calls),capture_output=True,timeout=24)
    need(p.returncode==0,'Lab bridge failed '+str(p.returncode)+' '+p.stderr.decode(errors='replace')[-350:])
    x=[json.loads(z) for z in p.stdout.splitlines() if z.strip()]
    need(len(x)==2 and x[0].get('id')==1 and x[1].get('id')==2,'malformed MCP response')
    v=x[-1]
    if 'error' in v:raise RuntimeError(str(v['error'].get('message','MCP error'))[:300])
    result=v['result'];message=result['content'][0]['text']
    need(not result.get('isError'),message[:300])
    return json.loads(message)
def check_status(s,idle):
    need(s['phase']=='open' and s['mcp'] and not s['guard'] and not s['engine'] and not s.get('error'),'Lab paused, Unreal active, MCP offline or controller error.')
    need(0<=s['now']-s['heartbeat']<=6 and s['bundle']==BUNDLE,'Monitor delayed or bundle changed.')
    c=s['resources'];limits(c)
    need(s['coverage']==read(P/'records/diagnostic/coverage.json'),'Diagnostic coverage changed.')
    if idle:need(not s['queue'] and not s['worker'],'Other lab work is active. No new work submitted.')
    return c
def limits(c):
    need(c['kvm'] is True and 0<c['cpus']<=c['hostcpus']//2 and 0<c['ram']<=c['hostram']//2,'KVM unavailable or half-host ceiling exceeded.')
def valid_job(j,target,jid):
    need(j['id']==jid and j['bundle']==BUNDLE and j['kind']=='compare' and j['mode']=='kvm' and j['target']==target and j['actor']=='codex','job provenance mismatch')
    a,b=j['plan']
    need(a['arm']=='reference' and b==dict(a,arm=target) and a['layer']=='kvm' and a['rounds']==2 and 1<=a['mb']<=12 and 384<=a['mib']<=1024,'unexpected plan')
def get_log(jid,n,tag):
    buf=bytearray()
    while True:
        v=rpc('evidence',{'job':jid,'attempt':n,'offset':len(buf)})
        need(v['job']['id']==jid and v['job']['attempts'][n-1]['tag']==tag and v.get('attempt')==n,'changed attempt')
        if v.get('log')=='No serial output yet' and 'offset' not in v:return b''
        need(v['offset']==len(buf),'page order')
        page=v['log'].encode('utf8')
        buf+=page
        need(len(buf)<=8*1024*1024,'oversize log')
        if v['next'] is None:return bytes(buf)
        need(page and v['next']==len(buf),'log pagination')
def accept(j,target,jid,logs):
    valid_job(j,target,jid)
    seen=set();rows=[]
    need(j['state']=='complete' and len(logs)==len(j['attempts']),'incomplete job')
    for a,raw in zip(j['attempts'],logs):
        need(a['tag'] not in seen and a['step']==len(rows)+1 and a['slot']==j['plan'][len(rows)],'attempt sequence')
        seen.add(a['tag'])
        if raw:need(sha(raw)==a.get('sha256'),'serial checksum')
        if a['status']=='interrupted':continue
        need(a['status']=='verified' and a.get('exit')==0 and a.get('forced_stop') is False and raw,'failed or missing attempt')
        limits(a['limits'])
        need(re.fullmatch('(?:sha256:)?[a-f0-9]{64}',a['image']) and a['image'] in a['command'],'missing Podman image identity')
        rows.append(serial(raw,a['slot'],a['tag'],a['limits']))
    need(len({a['image'] for a in j['attempts'] if a['status']=='verified'})==1,'image changed within pair')
    need(len(rows)==2 and rows==j['done'] and j['summary']['boots']==2 and j['summary']['widths']==sorted({v['width'] for v in rows}) and j['summary']['digest']==oracle()[1] and j['summary']['promotion']=='HOLD','job summary mismatch')
    return rows
def run_target(target,attach=None):
    key='KVM-'+target
    with t.lock():
        entries=t.rows_checked()
        if t.latest(entries).get(key,{}).get('state')=='DONE':
            print(target,'already collected');return
    root=Path('local/jobs')/target
    intent=t.safe(root/'intent.json');jobfile=t.safe(root/'id.txt')
    if attach:
        need(not jobfile.exists() and re.fullmatch('[a-f0-9]{12}',attach),'an ID is already recorded or invalid')
        valid_job(rpc('evidence',{'job':attach})['job'],target,attach)
        save(root/'id.txt',(attach+'\n').encode())
    if not jobfile.exists():
        need(not intent.exists(),'Submission outcome unknown. Check Run history and attach the existing ID. No second request sent.')
        status=rpc('status');caps=check_status(status,True)
        req=dict(actor='codex',kind='compare',mode='kvm',target=target)
        save(root/'intent.json',pretty(dict(request=req,caps=caps,runtime=BUNDLE,when=t.utc())))
        j=rpc('submit',req)
        need(re.fullmatch('[a-f0-9]{12}',j['id']),'invalid job id')
        save(root/'id.txt',(j['id']+'\n').encode())
    jid=jobfile.read_text().strip()
    need(re.fullmatch('[a-f0-9]{12}',jid),'invalid job id')
    deadline=time.monotonic()+2400
    prev=None
    while time.monotonic()<deadline:
        check_status(rpc('status'),False)
        j=rpc('evidence',{'job':jid})['job']
        valid_job(j,target,jid)
        step=(j['state'],len(j['done']),len(j['attempts']))
        if step!=prev:
            prev=step
            message=f"{jid} {target} · {step[0]} · {step[1]}/2 boots · {step[2]} attempts"
            print(message,flush=True)
            if j['state'] not in ('complete','blocked','cancelled'):event(key,'RUNNING',message,j,[str(root/'id.txt')])
        if step[0] in ('complete','blocked','cancelled'):
            files=[save(root/(sha(pretty(j))+'.json'),pretty(j)),str(root/'id.txt')]
            logs=[]
            for n,a in enumerate(j['attempts'],1):
                need(re.fullmatch('[a-f0-9]{24}',a['tag']),'malformed attempt')
                raw=get_log(jid,n,a['tag']);logs.append(raw)
                if raw:files.append(save(root/(a['tag']+'.serial'),raw))
            try:results=accept(j,target,jid,logs)
            except Exception as e:
                event(key,'FAILED',f'{jid} retained · {e}',j,files)
                raise
            event(key,'DONE',f'{jid} two direct KVM protocol checks passed · {len(logs)-2} interrupted attempts excluded.',{'job':jid,'results':results,'runtime_sha256':BUNDLE,'diagnostic_pins':read(P/'records/diagnostic/coverage.json'),'controller_head':j['head']},files)
            print(jid,'verified. Promotion held.',flush=True)
            return
        time.sleep(3)
    raise TimeoutError('Collector stopped waiting. Check the dashboard before resuming. Saved job IDs will be reused.')
def collect(link=None):
    with t.lock('.collector.lock'):
        with t.lock():r=t.rows_checked()
        if t.closed(r):return
        census()
        if all(t.latest(r).get('KVM-'+x,{}).get('state')=='DONE' for x in TARGETS):return
        key='LIVE'
        try:
            current=rpc('status');caps=check_status(current,False)
            need(t.digest(BASE/'runtime.tar.gz')==BUNDLE,'Local runtime archive hash mismatch')
            need(t.digest(BASE/'proof/kernel.config')==current['coverage']['config'],'Local configuration mismatch')
            event('LIVE','DONE','Installed adapter reports open, guard clear, pinned diagnostic bundle and KVM capability.',dict(bundle=current['bundle'],phase=current['phase'],guard=current['guard'],mcp=current['mcp'],cpus=caps['cpus'],ram=caps['ram'],kvm=caps['kvm'],hostcpus=caps['hostcpus'],hostram=caps['hostram']))
            for x in TARGETS:
                key='KVM-'+x
                if link and x!=link[0]:continue
                run_target(x,link[1] if link else None)
        except (Exception,KeyboardInterrupt) as e:
            why=(str(e) or type(e).__name__)[:750]
            with t.lock():
                rows=t.rows_checked();last=t.latest(rows).get(key,{})
            if last.get('state') not in ('FAILED','DONE'):
                event(key,'BLOCKED',why,{'where':key,'reason':why,'at':t.utc(),'exception':type(e).__name__,'trace':traceback.format_exc()[-2800:]})
            raise
def export():
    with t.lock():
        r=t.rows_checked()
        out=P/('KFT-RETURN-'+r[-1]['hash'][:12]+'.zip')
        if not out.exists():
            b=io.BytesIO()
            with zipfile.ZipFile(b,'w',zipfile.ZIP_DEFLATED) as z:
                for x in ('ledger.jsonl','ledger.head','baseline.json','README.md','plan.json','reviews/claude-request.txt'):
                    z.write(P/x,x)
                for u in r:
                    if u['case'] not in ('LIVE','ORIGINAL','KVM-candidate','KVM-corrected','PRIOR','SCAN','REVIEW'):continue
                    for art in u['artifacts']:
                        if art['source'].startswith('local/prior/'):continue
                        if art['path'] not in z.namelist():z.write(P/art['path'],art['path'])
            t.write(out,b.getvalue())
        from mirror import sync
        sync()
        print('Local return packet (review before sharing)',out,flush=True)
if __name__=='__main__':
    os.umask(0o077)
    try:
        args=sys.argv[1:]
        need(args in ([],['scan'],['export']) or (len(args)==3 and args[0]=='attach' and args[1] in TARGETS),'Use scan, export, attach TARGET JOB or no arguments.')
        if args==['scan']:census()
        elif args!=['export']:collect(args[1:] if args else None)
    except (Exception,KeyboardInterrupt) as e:
        print('HOLD —',str(e) or 'Collector interrupted. Existing jobs remain in your dashboard.',file=sys.stderr)
        sys.exit(2)
    finally:
        if sys.argv[1:] not in (['scan'],['export']):
            from share import try_share
            try_share()
        try:export()
        except Exception as e:print('Could not export the local packet —',e,file=sys.stderr)
