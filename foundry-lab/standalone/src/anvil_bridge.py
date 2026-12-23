"""Anvil (the whole-function conversion engine) as seen from the dashboard.

Reads Anvil through its own command line and never imports its code, so a fault in either program cannot take the
other down. Every function here returns; none raises into the controller's status path."""
from pathlib import Path
import json,os,subprocess as sp,threading,time

LAUNCHER=Path(os.environ.get('FOUNDRY_ANVIL') or Path.home()/'Documents/kernel-foundry/anvil/bin/anvil')
_lock=threading.Lock();_state=dict(available=False,reason='Not read yet');_thread=None;_at=0.0;_more=dict(key=None,addable=None,later=None)

def available():return LAUNCHER.is_file() and os.access(LAUNCHER,os.X_OK)

def _read():
    if not available():return dict(available=False,reason='Anvil is not installed in '+str(LAUNCHER.parent.parent))
    try:
        p=sp.run([str(LAUNCHER),'dash'],capture_output=True,text=True,timeout=12,stdin=sp.DEVNULL)
        if p.returncode:return dict(available=False,reason='Anvil status failed: '+(p.stderr or p.stdout).strip()[-160:])
        d=json.loads(p.stdout);d['available']=True;d['read']=time.time()
        # With an empty queue, say what could be queued next. The census count is slow, so only when the store changed.
        if not d.get('queued') and d.get('engine')!='running':
            key=json.dumps(d.get('counts'),sort_keys=True)
            if _more['key']!=key:
                q=sp.run([str(LAUNCHER),'next'],capture_output=True,text=True,timeout=60,stdin=sp.DEVNULL)
                n=json.loads(q.stdout) if q.returncode==0 else {}
                _more.update(key=key,addable=n.get('addable'),later=n.get('later'))
            d['addable']=_more['addable'];d['later']=_more['later']
        return d
    except (OSError,ValueError,sp.TimeoutExpired) as err:
        return dict(available=False,reason='Anvil status unavailable: '+str(err)[:160])

def _loop():
    global _state,_at
    while True:
        fresh=_read()
        with _lock:_state=fresh;_at=time.monotonic()
        time.sleep(4)

def snapshot():
    """Latest reading, refreshed by a background thread so a slow answer never delays the dashboard."""
    global _thread
    with _lock:
        if _thread is None and available():
            _thread=threading.Thread(target=_loop,daemon=True);_thread.start()
        elif not available():return dict(available=False,reason='Anvil is not installed in '+str(LAUNCHER.parent.parent))
        return dict(_state)

def refresh():
    global _state,_at
    fresh=_read()
    with _lock:_state=fresh;_at=time.monotonic()
    return dict(fresh)

def _quiet(*args):
    if not available():return False
    try:return sp.run([str(LAUNCHER),*args],capture_output=True,timeout=12,stdin=sp.DEVNULL).returncode==0
    except (OSError,sp.TimeoutExpired):return False

def pause():return _quiet('pause')
def resume():return _quiet('resume')

def queue_more():
    """Queue every function this Anvil version supports that is not in its store yet. Spends no model calls."""
    if not available():raise ValueError('Anvil is not installed')
    try:p=sp.run([str(LAUNCHER),'add','--headers','--tier','T0,T1'],capture_output=True,text=True,timeout=180,stdin=sp.DEVNULL)
    except (OSError,sp.TimeoutExpired) as err:raise ValueError('Anvil could not queue functions: '+str(err)[:120])
    if p.returncode:raise ValueError('Anvil could not queue functions: '+(p.stderr or p.stdout).strip()[-160:])
    _more['key']=None
    try:return json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError,IndexError):return dict(added=None)

def start():
    """Start one run of the queue. The launcher puts it in its own capped systemd scope, outside this service."""
    if not available():raise ValueError('Anvil is not installed')
    now=refresh()
    if not now.get('available'):raise ValueError(now.get('reason','Anvil is unavailable'))
    if now.get('engine')=='running':raise ValueError('Anvil is already running')
    if not now.get('queued'):raise ValueError('Nothing is waiting in the Anvil queue')
    log=Path(now['state']).parent/'run.log'
    with open(log,'ab') as f:
        sp.Popen([str(LAUNCHER),'run','--until-idle'],stdin=sp.DEVNULL,stdout=f,stderr=f,start_new_session=True)
    return dict(started=True,log=str(log))
