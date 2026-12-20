"""The owner CLI and the private controller client."""
from host import *
import platform,tempfile,sys,urllib.request,socket,http.client,zipfile,contextlib,signal

from journal import Journal
UNITFILE=HOME/'.config/systemd/user'/UNIT
ENTRY=HOME/'.local/share/applications/foundry-lab.desktop'
CLI=HOME/'.local/bin/foundry-lab'
SAVE=STORE/'installation.json'
ADDR='http://127.0.0.1:'+str(PORT)
def wait_for(fn,secs=25):
    until=time.monotonic()+secs
    while True:
        try:return fn()
        except Exception:
            if time.monotonic()>until:raise
            time.sleep(.4)
def dashboard(op=None,args=None):
    tok=(STORE/'ticket').read_text()
    req=urllib.request.Request(ADDR+('/control' if op else '/state'),data=encode(dict(op=op,args=args or {})).encode() if op else None,
                  headers={'X-Lab-Key':tok,'Origin':ADDR,'Content-Type':'application/json'})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=45) as r:return json.load(r)
def ensure_state(target):
    s=dashboard()
    demand(s['phase']==target,s['error'] or s['message'])
    return s
def display():
    wait_for(dashboard)
    url=ADDR+'/#'+(STORE/'ticket').read_text()
    if (os.getenv('DISPLAY') or os.getenv('WAYLAND_DISPLAY')) and shutil.which('xdg-open'):
        subprocess.Popen(['xdg-open',url],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    else:print('Open locally in the desktop session with ~/.local/bin/foundry-lab open')
def show(s):
    print('Lab',s['phase'],'·',s['message'],s['error'])
    print('Local gate',('ready' if s.get('ready') else 'closed'),'· Unreal',s['engine'] or 'clear','· jobs',len(s['queue']))
    print('Latest checkpoint',s['saved'] or 'none yet')
