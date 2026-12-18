"""The owner CLI and the reversible MCP v2 systemd integration."""
from host import *
import platform,tempfile,sys,urllib.request,socket,http.client,zipfile,contextlib,signal
from bridge import FS,LAB,request
from journal import Journal
UNITFILE=HOME/'.config/systemd/user'/UNIT
ENTRY=HOME/'.local/share/applications/foundry-lab.desktop'
CLI=HOME/'.local/bin/foundry-lab'
SAVE=STORE/'installation.json'
ORIGINS=['https://chatgpt.com','https://claude.ai','chrome-extension://kngiafgkdnlkgmefdafaibkibegkcaef']
ADDR='http://127.0.0.1:'+str(PORT)
def probe(port=3006,origin=ORIGINS[0],call=None):
    with contextlib.closing(http.client.HTTPConnection('127.0.0.1',port,timeout=8)) as channel:
        channel.request('GET','/sse',headers={'Accept':'text/event-stream','Origin':origin})
        s=channel.getresponse()
        demand(s.status==200 and s.getheader('Content-Type','').startswith('text/event-stream'),'MCP stream not ready')
        demand(s.getheader('Access-Control-Allow-Origin')==origin,'Unexpected origin policy')
        def event():
            data=[]
            for _ in range(64):
                line=s.readline(1000000)
                demand(line,'MCP stream ended')
                if not line.strip() and data:return b'\n'.join(data).decode()
                if line.startswith(b'data:'):data.append(line[5:].strip())
            raise ValueError('MCP event missing')
        dest=event()
        demand(re.fullmatch(r'/message\?sessionId=[A-Za-z0-9_-]{8,128}',dest),'Unexpected MCP endpoint')
        def rpc(method,args,i=0):
            q=dict(jsonrpc='2.0',method=method,params=args)
            if i:q.update(id=i)
            with contextlib.closing(http.client.HTTPConnection('127.0.0.1',port,timeout=8)) as c:
                c.request('POST',dest,encode(q).encode(),{'Content-Type':'application/json','Origin':origin})
                r=c.getresponse();demand(r.status in (200,202,204),'MCP POST failed');r.read()
            if i:
                v=json.loads(event());demand(v.get('id')==i and 'result' in v,'MCP response invalid')
                return v['result']
        rpc('initialize',dict(protocolVersion='2024-11-05',capabilities={},clientInfo=dict(name='lab-check',version='1')),1)
        rpc('notifications/initialized',{})
        names={x['name'] for x in rpc('tools/list',{},2)['tools']}
        demand(names=={'foundry.'+n for n in TOOLS}|{'lab.'+t['name'] for t in LAB},'Tool inventory differs '+str(sorted(names)))
        if call:return rpc('tools/call',dict(name=call[0],arguments=call[1]),3)
        return len(names)
def wait_for(fn,secs=25):
    until=time.monotonic()+secs
    while True:
        try:return fn()
        except Exception:
            if time.monotonic()>until:raise
            time.sleep(.4)
def config():
    return dict(mcpServers={key:dict(command='/usr/bin/python3',args=['-E','-s','-B',str(APP/'src/bridge.py'),mode]) for key,mode in [('foundry','files'),('lab','lab')]})
def quote(x):
    return '"'+str(x).replace('\\','\\\\').replace('"','\\"').replace('%','%%').replace('$','$$')+'"'
def definitions():
    controller=APP/'src/controller.py';owner=APP/'src/owner.py'
    cmd=' '.join(map(quote,['/usr/bin/node',NODE,'--config',APP/'lab-proxy.json','--outputTransport','sse','--host','127.0.0.1','--port','3006','--logLevel','none','--cors',*ORIGINS]))
    return {UNITFILE:f'''[Unit]
Description=Foundry Lab local dashboard and guest queue
StartLimitIntervalSec=60
StartLimitBurst=4

[Service]
Type=exec
Environment=PATH=/usr/local/bin:/usr/bin:/bin
ExecStart=/usr/bin/python3 -E -s -B {quote(controller)}
Restart=on-failure
RestartSec=3
Delegate=yes
KillMode=mixed
TimeoutStopSec=48
UMask=0077
LimitCORE=0

[Install]
WantedBy=default.target
''',DROP:f'''[Unit]
BindsTo=foundry-lab.service
After=foundry-lab.service
ConditionPathExists=!%h/.local/state/foundry-lab/paused

[Service]
Environment=PATH=/usr/local/bin:/usr/bin:/bin
ExecStart=
ExecStart={cmd}
''',CLI:f'''#!/bin/sh
exec /usr/bin/python3 -E -s -B "{owner}" "$@"
''',ENTRY:f'''[Desktop Entry]
Type=Application
Name=Foundry Lab
Comment=Save and pause shared kernel experiments
Exec="{CLI}" open
Icon={APP}/assets/mark.svg
Terminal=false
Categories=Development;
Actions=Pause;

[Desktop Action Pause]
Name=Pause and save
Exec="{CLI}" pause
''' }
def active(*args):
    return subprocess.run(['systemctl','--user',*args,OLD],capture_output=True,timeout=10).returncode==0
def dashboard(op=None):
    tok=(STORE/'ticket').read_text()
    req=urllib.request.Request(ADDR+('/control' if op else '/state'),data=encode(dict(op=op)).encode() if op else None,
                  headers={'X-Lab-Key':tok,'Origin':ADDR,'Content-Type':'application/json'})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=5) as r:return json.load(r)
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
    print('MCP',('active' if s['mcp'] else 'offline'),'· Unreal',s['engine'] or 'clear','· jobs',len(s['queue']))
    print('Latest checkpoint',s['saved'] or 'none yet')
def restore(meta):
    ctl('stop',OLD)
    ctl('disable','--now',UNIT)
    for p in definitions():
        if p.exists() and sha(p)==meta['hashes'][str(p)]:p.unlink()
    ctl('daemon-reload')
    if not meta['enabled']:ctl('disable',OLD)
    if meta['active']:ctl('start',OLD)
    if APP.exists():
        prev=APP.with_name('foundry-lab.retired-'+str(time.time_ns()))
        APP.rename(prev)
        print('Retained application files in',prev)
    SAVE.unlink(missing_ok=True)
def install():
    demand(os.geteuid()!=0,'Install as your desktop user, without sudo')
    demand(platform.machine()=='x86_64' and sys.platform.startswith('linux'),'This build requires x86-64 Linux')
    demand(re.fullmatch('/[a-zA-Z0-9_./-]+',str(HOME)),'Unsupported home path')
    demand(Path('/sys/fs/cgroup/cgroup.controllers').is_file(),'Requires cgroup v2')
    demand(all(shutil.which(x) for x in ('podman','systemctl','node')),'Install Podman and Node.js first')
    demand(shutil.which('node')=='/usr/bin/node' or Path('/usr/bin/node').exists(),'Expected the system Node binary')
    demand(NODE.is_file() and FS.is_file(),'The pinned Foundry Service v2 installation is missing')
    demand((UNITFILE.parent/OLD).is_file() and str(NODE) in (UNITFILE.parent/OLD).read_text(),'Different original service. No change made.')
    demand(all(p.is_dir() and p.resolve()==p for p in SCOPES),'The three original project roots must exist')
    oldconfig=json.loads((PIN/'foundry.json').read_text())
    demand(oldconfig=={'mcpServers':{'foundry':{'command':'/usr/bin/node','args':[str(FS),'--read-only','--confine-roots',*map(str,SCOPES)]}}},'The original read-only scope has changed. Left it alone.')
    demand(not APP.exists() and not APP.is_symlink() and not SAVE.exists(),'Already installed. Open Foundry Lab from the app menu.')
    paths=definitions()
    for p in paths:demand(not p.exists() and not p.is_symlink(),'Path already exists '+str(p))
    other=ctl('show',OLD,'--property=DropInPaths','--value').split()
    demand(all(x.startswith('/usr/lib/systemd/user/service.d/') for x in other),'Existing MCP override. No change made.')
    demand(disk_free(),'Keep at least 1.5 GiB free in your home directory')
    info=json.loads(run('podman','--remote=false','info','--format','json',timeout=30))
    host=info['host'];demand(host['security']['rootless'] and host['cgroupVersion']=='v2','Need rootless Podman with cgroup v2')
    if resources()['kvm'] and host['ociRuntime']['name']!='crun':print('KVM device group access requires crun. Software mode is available.')
    meta=dict(active=active('is-active'),enabled=active('is-enabled'),hashes={str(k):hashlib.sha256(v.encode()).hexdigest() for k,v in paths.items()})
    STORE.mkdir(parents=True,exist_ok=True)
    if unreal():atomic(GUARD,'Unreal active at installation')
    APP.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=APP.parent) as t:
        stage=Path(t)/'app'
        shutil.copytree(BASE,stage,ignore=shutil.ignore_patterns('__pycache__'))
        atomic(stage/'lab-proxy.json',encode(config()))
        stage.rename(APP)
    try:
        for p,body in paths.items():
            p.parent.mkdir(parents=True,exist_ok=True)
            with p.open('x') as f:f.write(body)
            if p==CLI:p.chmod(0o700)
            else:p.chmod(0o600)
        atomic(SAVE,encode(meta))
        ctl('daemon-reload')
        ctl('enable','--now',UNIT)
        state=wait_for(dashboard)
        ctl('enable',OLD)
        if state['guard'] or state['phase']!='open':
            ctl('stop',OLD);wait_for(lambda:ensure_state('paused'),55)
        else:
            ctl('restart',OLD);wait_for(probe,35)
            result=probe(origin=ORIGINS[1],call=('lab.status',{}))
            demand(not result.get('isError'),'MCP status probe failed')
            print('Verified the 10 original read-only tools and 6 lab tools over IPv4 SSE.')
    except BaseException:
        print('Activation failed. Returning to the prior service.')
        restore(meta);raise
    print('Installed Foundry Lab. No kernel is installed on your host.')
    print('Brave MCP • http://127.0.0.1:3006/sse')
    print('Launch from your app menu or use',CLI)
    display()
def disk_free():return shutil.disk_usage(HOME).free>1536*1024*1024
def main(action):
    os.umask(0o077)
    if action=='install':install();return
    if action=='uninstall':
        meta=json.loads(SAVE.read_text())
        for p in definitions():demand(p.is_file() and sha(p)==meta['hashes'][str(p)],'Local edits detected • '+str(p))
        dashboard('pause');wait_for(lambda:ensure_state('paused'),80)
        restore(meta);print('Restored the prior MCP service state. Lab receipts and the cached Podman image remain.');return
    if action=='verify':
        print('Journal chain',Journal().verify())
        state=dashboard();show(state)
        if state['phase']=='open':print('Tools',probe())
        return
    if action=='open':
        ctl('start',UNIT);display();return
    if action in ('pause','resume'):
        dashboard(action)
        show(wait_for(lambda:ensure_state('paused' if action=='pause' else 'open'),85));return
    if action=='status':show(dashboard());return
    raise ValueError('Use install, open, pause, resume, status, verify or uninstall')
if __name__=='__main__':
    try:main(sys.argv[1] if len(sys.argv)>1 else 'open')
    except Exception as e:print('Foundry Lab stopped •',e,file=sys.stderr);sys.exit(1)
