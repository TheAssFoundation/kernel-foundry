"""Only this controller-side adapter runs the signed-in command line clients."""
from host import APP, HOME, STORE, atomic, sha
from pathlib import Path
from turn_packet import need, clean_json, pack, SCHEMA
import threading
import os, time, shutil, signal, json, subprocess, sys, re

DIR=STORE/'turns'
CONFIG=DIR/'clients.json'
EXCHANGE=APP/'src/kft738_exchange.py'
PIN='6301afeb47e92d48a3fcb9cc3ea02f4395837a96f613eefbd947f24308cf27d6'
MAX_TIME=1800
SCOPE='foundry-handoff.scope'
SYSTEMD='/usr/bin/systemd-run'
SYSTEMCTL='/usr/bin/systemctl'
TASKSET='/usr/bin/taskset'
FLAGS={'codex':('--ignore-user-config','--output-last-message','--ephemeral','--output-schema','--skip-git-repo-check','--sandbox'),
       'claude':('--restricted','--strict-mcp-config','--no-session-persistence','--permission-mode','--output-format','--tools')}

# A monitor verification and an append otherwise race for track.py's
# nonblocking lock. Take this before the controller lock (HTTP callbacks).
exchange_lock=threading.RLock()

def exchange(name='status', **args):
    with exchange_lock:return _exchange(name,**args)

def _exchange(name, **args):
    need(EXCHANGE.is_file() and not EXCHANGE.is_symlink() and sha(EXCHANGE)==PIN,'Foundry Exchange version changed. Check the installed adapter.')
    need(name in ('status','note','coverage','evidence','review','submit','verify-ledger'),'Unsupported operation')
    # track.py uses LOCK_NB. Retry only explicit contention on the read-only probe.
    for delay in (0,.08,.2,.4):
        if delay:time.sleep(delay)
        p=subprocess.run(['/usr/bin/python3','-I','-S','-B',str(EXCHANGE),name],input=pack(args),capture_output=True,timeout=19,text=True)
        if name!='verify-ledger' or p.returncode!=1:break
        try:failure=json.loads(p.stdout)
        except ValueError:break
        if not isinstance(failure,dict) or not str(failure.get('error','')).startswith('BlockingIOError during local exchange.'):break
    if name=='verify-ledger' and (p.returncode or not p.stdout):
        reason='ledger lock busy' if p.returncode==1 and 'BlockingIOError during local exchange.' in p.stdout else 'unconfirmed result'
        raise ValueError(f'Ledger verification failed ({reason}, exit {p.returncode}). Reconcile before retrying.')
    need(p.returncode==0 and p.stdout,'No confirmed exchange result. Reconcile ledger and journal before retrying.')
    resp=json.loads(p.stdout)
    need(type(resp)==dict and set(resp)=={'result'},'Missing Exchange result')
    return resp['result']

def config():
    cfg=json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
    need(isinstance(cfg,dict),'Invalid client configuration')
    return cfg

def locate(actor):
    cfg=config()
    name=cfg.get(actor,'')
    paths=[HOME/'.local/bin',HOME/'.npm-global/bin',HOME/'.bun/bin',HOME/'.volta/bin',HOME/'.local/share/pnpm']
    paths+=sorted((HOME/'.nvm/versions/node').glob('*/bin'),reverse=True)
    if name:
        need(Path(name).is_absolute(),'Client path must be absolute')
    for n in [name,*[str(p/actor) for p in paths],shutil.which(actor) or '']:
        if n and Path(n).is_absolute() and Path(n).is_file() and os.access(n,os.X_OK):
            return str(n)
    return ''

def client_env(exe):
    env={k:os.environ[k] for k in ('HOME','USER','LOGNAME','LANG','LC_ALL','XDG_RUNTIME_DIR','DBUS_SESSION_BUS_ADDRESS','XDG_CONFIG_HOME','XDG_DATA_HOME','XDG_STATE_HOME') if k in os.environ}
    # Deliberately leave API keys, provider overrides and injected commands out.
    env.update(HOME=str(HOME),PATH=str(Path(exe).parent)+':/usr/local/bin:/usr/bin:/bin',
               TERM='dumb',NO_COLOR='1',DISABLE_AUTOUPDATER='1',CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC='1')
    return env

def preflight(actor=None):
    need(actor is None or actor in FLAGS,'Unexpected client')
    for name in (FLAGS if actor is None else (actor,)):
        actor,flags=name,FLAGS[name]
        exe=locate(actor)
        need(exe, actor.title()+' CLI missing from the service path. See clients.json in the handoff folder.')
        p=subprocess.run([exe,*(['exec'] if actor=='codex' else []),'--help'],stdin=subprocess.DEVNULL,cwd=DIR,
                         env=client_env(exe),capture_output=True,text=True,timeout=10)
        need(p.returncode==0,'Could not start '+actor+' --help. Check its executable and Node path.')
        missing=[k for k in flags if k not in p.stdout+p.stderr]
        need(not missing,'Update '+actor+' CLI first. Missing '+', '.join(missing))
    need(os.access(SYSTEMD,os.X_OK) and os.access(TASKSET,os.X_OK),'This worker needs systemd-run and taskset.')

def valid_model(v):
    return isinstance(v,str) and (not v or bool(re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.:/+-]{0,110}',v)))

def freeze(overrides=None):
    cfg=config()
    if overrides is None:overrides={}
    need(type(overrides)==dict and set(overrides)<=set(FLAGS),'Unexpected model map')
    result={a:overrides.get(a,cfg.get(a+'_model','fable' if a=='claude' else '')) for a in FLAGS}
    need(all(valid_model(v) for v in result.values()),'Invalid model ID')
    return result

def catalog():
    try:
        entries=json.loads((HOME/'.codex/models_cache.json').read_text())['models']
        ids=[m['slug'] for m in entries if m.get('visibility')=='list' and valid_model(m.get('slug'))]
    except (OSError,ValueError,KeyError,TypeError,AttributeError):ids=[]
    return dict(codex=ids[:80],claude=['sonnet','opus','haiku','fable'])

def command(actor, work, caps, models=None):
    exe=locate(actor)
    need(exe,'The '+actor+' executable is unavailable.')
    model=freeze(models)[actor]
    need(isinstance(model,str) and (not model or re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.:/+-]{0,110}',model)), 'Invalid model name')
    which=['--model',model] if model else []
    if actor=='codex':
        atomic(work/'schema.json',pack(SCHEMA))
        args=[exe,'exec','--ignore-user-config','--skip-git-repo-check','--ephemeral','--sandbox','read-only',
              '-c','project_doc_max_bytes=0','-c','web_search="disabled"','-c','features.shell_tool=false','-c','features.apps=false',
              '-c','features.plugins=false','-c','features.hooks=false','-c','features.browser_use=false',
              '-c','features.view_image=false','-c','features.image_generation=false','-c','features.goals=false',
              '-c','features.skip_host_skill_discovery=true','-c','features.memories=false',
              '-c','features.multi_agent=false','-c','features.multi_agent_v2=false',
              '--output-schema',str(work/'schema.json'),'--output-last-message',str(work/'answer.json'),*which,'-']
    else:
        args=[exe,'-p','--restricted','--tools','','--strict-mcp-config',
              '--permission-mode','dontAsk','--no-session-persistence','--output-format','json',*which]
    ids=caps['ids']
    need(ids and len(ids)<=caps['cpus'] and all(type(x)==int and x>=0 for x in ids),'CPU affinity is unavailable.')
    limit=min(4096,caps['ram'])
    need(limit>=512 and caps['available']>limit+1024,'Insufficient free memory for background work')
    prefix=[SYSTEMD,'--user','--scope','--quiet','--collect','--unit='+SCOPE,
            '--property=CPUQuota='+str(100*min(len(ids),2))+'%', '--property=MemoryMax='+str(limit)+'M',
            '--property=RuntimeMaxSec='+str(MAX_TIME+30)+'s','--property=TasksMax=256',
            '--',TASKSET,'-c',','.join(map(str,ids)),'/usr/bin/nice','-n','10']
    return prefix+args, client_env(exe), model or 'CLI default'

def terminate(p):
    # This is a private session. Also stop descendants which detached inside the transient scope.
    try:os.killpg(p.pid,signal.SIGTERM)
    except ProcessLookupError:pass
    try:
        subprocess.run([SYSTEMCTL,'--user','stop','--no-block',SCOPE],
                       capture_output=True,timeout=2)
    except (OSError, subprocess.TimeoutExpired):pass
    try:p.wait(2)
    except subprocess.TimeoutExpired:pass
    try:os.killpg(p.pid,signal.SIGKILL)
    except ProcessLookupError:pass
    p.wait(3)

def claude_limit(path):
    # Report only a fixed diagnosis. Never forward CLI output to the dashboard.
    try:
        if path.is_symlink() or path.stat().st_size>1048576:return False
        response=json.loads(path.read_bytes())
        if not isinstance(response,dict) or response.get('is_error') is not True:return False
        result=response.get('result')
        return isinstance(result,str) and 'limit' in result.lower() and 'reset' in result.lower()
    except (ValueError,OSError):return False

class BadAnswer(ValueError):pass

def answer_json(raw):
    try:return clean_json(raw)
    except ValueError as exc:raise BadAnswer('Malformed JSON response') from exc

def codex_evidence(folder, requested):
    """Only the CLI preamble identifies selection. Never infer it from generated text."""
    path=folder/'client.err'
    need(path.is_file() and not path.is_symlink() and path.stat().st_size<=8*1024**2,
         'Codex CLI log missing or oversized')
    raw=path.read_bytes()
    header,sep,_=raw[:16384].partition(b'\nuser\n')
    lines=header.decode('utf8','replace').splitlines()
    starts=[i for i,line in enumerate(lines) if re.fullmatch(r'OpenAI Codex v[0-9]+\.[0-9]+\.[0-9]+',line)]
    need(sep and 'user' not in lines and len(starts)==1 and lines[starts[0]+1:starts[0]+2]==['--------'] and
         lines[-1]=='--------' and lines.count('--------')==2,'Codex CLI startup header missing or ambiguous')
    ids=[line[6:].strip() for line in lines[starts[0]+2:-1] if line.startswith('model:')]
    need(len(ids)==1 and ids[0] and valid_model(ids[0]) and ids[0]!='unreported','Codex CLI model missing or ambiguous')
    need(b'model rerouted:' not in raw,'Codex reported a possible model reroute. Review the run.')
    need(requested=='CLI default' or ids[0]==requested,'Codex CLI selected a different model')
    from turn_packet import digest
    return dict(source='codex-cli-header',selected=ids[0],server_confirmed=None,stderr_sha256=digest(raw))

def verify_codex(folder,run):
    requested=run.get('requested','CLI default')
    proof=codex_evidence(folder,requested)
    client=json.loads((folder/'client.json').read_text())
    need(client.get('actor')=='codex' and client.get('model')==requested,'Codex request differs')
    # Historical receipts remain immutable. Recheck their original CLI evidence.
    if 'model_evidence' not in run:
        need((run.get('reported'),run['model']) in ((None,'CLI default'),('unreported','unreported')),
             'Missing Codex model evidence')
    else:
        need(run['model_evidence']==proof and run['reported']==run['model']==proof['selected'],
             'Codex model evidence changed')
    return proof

def agent_call(actor, folder, prompt, caps, check, cancel, launch, models=None):
    work=folder/'empty'
    work.mkdir(mode=0o700)
    args,env,model=command(actor,work,caps,models)
    atomic(folder/'request.txt',prompt)
    atomic(folder/'client.json',pack(dict(actor=actor,model=model,limit_seconds=MAX_TIME)))
    out,err=folder/'client.out',folder/'client.err'
    with (folder/'request.txt').open('rb') as stream,out.open('xb') as stdout,err.open('xb') as stderr:
        check()
        p=launch(lambda:subprocess.Popen(args,stdin=stream,stdout=stdout,stderr=stderr,env=env,cwd=work,start_new_session=True))
        try:
            until=time.monotonic()+MAX_TIME
            while p.poll() is None:
                cancel.wait(.35)
                check()
                need(time.monotonic()<until,'30 minute limit reached. Partial output saved.')
                need(out.stat().st_size+err.stat().st_size<8*1024**2,'Client log limit reached.')
        except BaseException:
            if p.poll() is None:terminate(p)
            raise
    check()
    detail='Check '+actor+' login, access and the private client log in '+folder.name+'.'
    if p.returncode and actor=='claude' and claude_limit(out):
        raise ValueError('Claude usage limit reached. Wait for the allowance to reset or select Codex explicitly. No automatic retry.')
    need(p.returncode==0,actor.title()+' exited '+str(p.returncode)+'. '+detail)
    path=work/'answer.json' if actor=='codex' else out
    need(path.is_file() and not path.is_symlink() and 0<path.stat().st_size<=1048576,detail)
    data=answer_json(path.read_text())
    reported='unreported'
    if actor=='codex':
        try:proof=codex_evidence(folder,model)
        except ValueError as exc:
            atomic(folder/'model-review.json',pack(dict(requested=model,reason=str(exc))))
            raise
        reported=proof['selected']
    if actor=='claude':
        need(type(data)==dict and data.get('type')=='result' and data.get('subtype')=='success' and data.get('is_error') is False,detail)
        reported=','.join(k for k in list((data.get('modelUsage') or {}).keys())[:3] if valid_model(k)) or reported
        data=answer_json(data.get('structured_output') or data.get('result'))
    return data,reported
