"""Local diagnostic material has no power to grant a qualification."""
from host import BASE,STORE,encode,demand,atomic,sha
import hashlib,json,re
from boot_diagnostics import inspect_serial

def context(raw):
    start=raw.find(b'Run /init');end=raw.find(b'KF CHILD /euler',max(0,start))
    missing=[label for pos,label in ((start,'Run /init'),(end,'KF CHILD /euler')) if pos<0]
    if end>=0:
        nl=raw.find(b'\n',end);end=len(raw) if nl<0 else nl+1
    else:end=len(raw)
    if start<0:start=max(0,end-8192)
    chunk=raw[start:end]
    if len(chunk)>8192:chunk=chunk[:4096]+b'\n[omitted middle]\n'+chunk[-4096:]
    return dict(missing=missing,offset=start,end=end,untrusted=chunk.decode(errors='backslashreplace'))

def attempt(a):
    tag=a['tag'];demand(re.fullmatch('[0-9a-f]{24}',tag),'Invalid tag')
    if not a.get('sha256'):
        return dict(tag=tag,arm=a['slot']['arm'],step=a['step'],status=a['status'],image=a.get('kernel'),exit=a.get('exit'),
                    sha256=None,oracle='unavailable',reason='No verified serial digest',quiet=a.get('start_control','not recorded'))
    path=STORE/'logs'/(tag+'.log');demand(path.resolve()==path and path.stat().st_size<=8388608,'Invalid log')
    raw=path.read_bytes();digest=hashlib.sha256(raw).hexdigest();demand(digest==a['sha256'],'Serial digest mismatch')
    text=raw.decode(errors='replace').replace('\r\n','\n').replace('\r','\n')
    check=inspect_serial(text,tag,a['slot']);oracle=json.loads((BASE/'proof/oracle.json').read_text())['pi']
    values=re.findall(r'KF6_EULER [^\n]{0,384}?value=(\d+)',text)
    verdict='missing' if not values else 'match' if len(values)==1 and values[0][:129]==oracle else 'disagreement or duplicate'
    markers={m:[v.start() for v in re.finditer(re.escape(m.encode()),raw)][:32] for m in ('KF6_EULER ','KF6_EULER_DONE','KF CHILD /euler','Run /init')}
    return dict(tag=tag,arm=a['slot']['arm'],step=a['step'],status=a['status'],image=a.get('kernel'),exit=a.get('exit'),
                path=str(path),sha256=digest,context=context(raw),positions=markers,oracle=verdict,diagnostics=check,
                quiet=a.get('start_control','not recorded'),reason=a.get('reason',''))

def packet(job):
    demand(re.fullmatch('[0-9a-f]{12}',job['id']) and job['kind']=='qualification','Unknown qualification')
    attempts=[attempt(a) for a in job['attempts']];spec=job['qualification']
    data=dict(job=job['id'],series=job.get('series',''),build=spec['build'],images=spec['images'],attempts=attempts,
              triage=job.get('triage',[]),skipped=job.get('skipped',[]),state=job['state'],credit=False,promotion='HOLD',next_action='Inspect missing records and quarantines before retrying')
    directory=STORE/'diagnostics';directory.mkdir(mode=0o700,exist_ok=True);demand(directory.resolve()==directory,'Redirected diagnostics')
    out=directory/(job['id']+'.json');raw=encode(data)+'\n'
    if not out.exists():atomic(out,raw)
    demand(not out.is_symlink() and out.read_text()==raw,'Diagnostic packet changed')
    return dict(receipt=str(out),digest=sha(out),attempts=[{k:a[k] for k in ('step','arm','status','sha256','oracle','exit')} for a in attempts],next_action=data['next_action'])
