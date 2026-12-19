"""Offline integration tests. Use the lab source tree, pinned Exchange and KFT seed, never live data.
Requires a local KFT test seed. Run python3 -B cycle/tests/integration.py after in an isolated account.
"""
from pathlib import Path
import os, sys, json, time, shutil, hashlib, http.server, tempfile, threading, runpy, urllib.request, urllib.error
level=sys.argv[1]

W=Path.cwd()
D=Path('kf-turns').resolve()
f=tempfile.TemporaryDirectory(prefix='offline-foundry-')
H=Path(f.name)
os.environ['HOME']=str(H)
assert Path.home()==H
os.environ['OPENAI_API_KEY']='not-really'
os.environ['ANTHROPIC_API_KEY']='not-really'
sys.dont_write_bytecode=True
APP=H/'.local/share/foundry-lab'
STORE=H/'.local/state/foundry-lab'
ROOT=STORE/'KernelFoundryTesting'
SRC=APP/'src'
shutil.copytree('ForgeLab/src',SRC,ignore=shutil.ignore_patterns('__pycache__'))
shutil.copytree('KernelFoundryTesting',ROOT,ignore=shutil.ignore_patterns('__pycache__'))
shutil.copytree('ForgeLab/assets',APP/'assets')
shutil.copytree('ForgeLab/proof',APP/'proof')
for nn in ('kft738_exchange.py','turn_worker.py'):shutil.copy(Path('lab-maint',level,'src',nn),SRC/nn)
shutil.copytree(Path('cycle/stage',level,'staged'),APP,dirs_exist_ok=True)
(ROOT/'.kf738-install.json').write_text('{}')
b=H/'.local/bin'
b.mkdir(parents=True)
for n in ['codex','claude']:
    (b/n).write_text((D/'fixture_client.py').read_text().replace("if mode=='quote':","""op=data['cycle']['next']
if data['cycle'].get('release') in ('1.3','1.3.3'):
    assert data['cycle']['editable_helpers']=={'native':[],'crc16':['int_pow','int_sqrt','num_digits'],'crc7_be':['int_pow','int_sqrt','num_digits','crc16'],'finish':['int_pow','int_sqrt','num_digits','crc16','crc7_be']}[op]
file={'native':'Kbuild','crc16':'crc16.rs','crc7_be':'crc7_be.rs','finish':'new-build.json'}[op]
k,f=next((k,f) for k,f in data['files'].items() if f['file']=='cycle/'+file)
quote=next(l[:70] for l in f['excerpts'][0]['text'].splitlines() if len(l.strip())>14)
r.update(action=op,helper='',body='',sources=[dict(id=k,quote=quote)])
if mode=='quote':"""))
    (b/n).chmod(0o700)
scope=b/'systemd-run'
scope.write_text('''#!/bin/sh
set -eu
while [ "$1" != "--" ]; do shift; done
shift
exec "$@"
''')
scope.chmod(0o700)
sys.path[:0]=[str(SRC),str(ROOT/'tools')]
import controller as C,turn_worker as client, turns as R, host as host,track as t,mirror
assert t.P==ROOT and host.HOME==H
client.SYSTEMD=str(scope)
client.SYSTEMCTL='/usr/bin/true'
R.INTERVAL=.04;R.GRACE=.8
C.ctl=lambda *a,**kw:'inactive'
C.service_up=lambda:False
lab=C.Lab()
lab.online=True
lab.caps.update(available=48000,hostram=63924,ram=31962)
lab.caps['ids']=sorted(os.sched_getaffinity(0))[:2];lab.caps.update(hostcpus=16,cpus=2)
r=lab.relay
def heart():
    while True:lab.heartbeat=int(time.time());time.sleep(.3)
threading.Thread(target=heart,daemon=True).start()
httpd=http.server.ThreadingHTTPServer(('127.0.0.1',30861),C.HTTP)
httpd.lab=lab
threading.Thread(target=httpd.serve_forever,daemon=True).start()
def ui(op=None,args=None,worker=False):
    url='http://127.0.0.1:30861'+('/agent' if worker else '/control' if op else '/state')
    headers={'X-Worker-Key':lab.agentkey} if worker else {'X-Lab-Key':lab.token}
    data=json.dumps(dict(op=op,args=args or {})).encode() if op else None
    req=urllib.request.Request(url,data,headers={**headers,'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req,timeout=3) as resp:return json.load(resp)
    except urllib.error.HTTPError as exc:
        raise ValueError(exc.read().decode()[:500]) from exc
def reject(fn):
    try:fn()
    except (ValueError,urllib.error.HTTPError,RuntimeError):return
    raise AssertionError('should reject')
def wait(fn,n=8):
    until=time.monotonic()+n
    while not fn():
        assert time.monotonic()<until,(r.d["message"],(H/'calls').read_text() if (H/'calls').exists() else 'no calls')
        time.sleep(.04)
def mode(name):(H/'mode').write_text(name)
def calls():
    return (H/'calls').read_text().splitlines() if (H/'calls').exists() else []
def args(num=2,start='current',retry=False):
    d=ui()['relay']
    return dict(head=d['live_head'],batch=d['batch'],start=start,limit=num,retry=d['last_tag'] if retry else '')
def start(*a,**kw):
    req=args(*a,**kw)
    assert ui('turn_start',req)['relay']['active']
    return req
def enter(phase):
    wait(lambda:r.d['phase']==phase or not r.d['active'])
    assert r.d['phase']==phase,r.d['message']
def finish(phase):
    assert r.quiet.wait(40),r.d['phase']
    assert r.d['phase']==phase,r.d['message']
    assert not r.d['active']
def post(actor,text):
    return client.exchange('note',action='record',actor=actor,case='IDENTITY',state='REPORTED',expected_head=R.head(),text=text,receipt='A manual test using a pinned receipt: '+text)
def initial():
    # Synthetic completed handoff on top of the test seed.
    assert mirror.sync()
    p=post('codex','Please check the linked object bytes from the pinned identity receipts. What did you observe?')
    assert p['journal'] and p['mirror']=='synced',p
    return p

import cycle as flow, forge_build as kit
def fake_build(relay,folder,stage,ledger):
    if (H/'mode').read_text()=='failbuild':raise ValueError('Simulated bad compiler flags')
    out=folder/'out'
    out.mkdir()
    (out/'control.log').write_text('Test only. Control evidence simulation\n')
    (folder/'build.log').write_text('Fixture compiler output\n')
    images={}
    for arm in kit.ARMS:
        dest=out/'1'/arm/'image.bzImage'
        dest.parent.mkdir(parents=True)
        dest.write_text(arm+('baseline' if arm=='reference' else str(stage)))
        images[arm]=host.sha(dest)
    return dict(stage=stage,recipe=kit.version(),source=kit.PIN,images=images,archives={'C':1137},compiled=kit.HELPERS[:stage],linked=kit.HELPERS[:stage],code={'test':str(stage)},flags='test',config='a'*64,log=host.sha(folder/'build.log'))
kit.readiness=lambda:[]
kit.preflight=lambda:lab.caps
kit.execute=fake_build
kit.verify_build=lambda out,stage:dict(stage=stage)
flow.resources=lambda:dict(lab.caps,kvm=True)
lab.caps['kvm']=True
mode('pass')
p=initial()
assert R.status_rows()[-1]['hash']==p['head']
print('PASS real tracker, exchange and journal wiring on local test copy',level,flush=True)
def qual_args():
    v=ui()['relay']
    return dict(head=v['live_head'],build=v['cycle']['selected'],batch=v['batch'],ticket=v['ticket'])
reject(lambda:ui('turn_qualify',qual_args(),True))
lab.engine=['UnrealEditor']
reject(lambda:start())
reject(lambda:ui('turn_qualify',qual_args()))
lab.engine=[]
assert flow.repeat('What exact byte ranges remain outside int_sqrt relocations for a linked-byte comparison?', [dict(seq=39,note='Does int_sqrt have seven R_X86_64_32S fields?')])==39
if '--peer' in sys.argv:
    fixture=Path(__file__).with_name('peer.py')
    exec(compile(fixture.read_text(),str(fixture),'exec'))
    sys.exit(0)
if '--blocked' in sys.argv:
    mode('failbuild')
    start(16)
    finish('held')
    assert not lab.book.jobs(True) and not flow.read_current() and R.status_rows()[-1]['state']=='BLOCKED'
    print('PASS failed build creates a blocked receipt without issuing a qualification')
    sys.exit(0)
start(16)
finish('complete')
v=ui()
assert r.d['changes']==3 and r.d['count']==4 and [x.split()[0] for x in calls()]==['claude','codex']*2
j,=lab.book.jobs(True)
assert j['kind']=='qualification' and j['qualification']['automatic'] and len(j['plan'])==4
assert v['relay']['cycle']['linked']==kit.HELPERS
assert ui('status',worker=True)['result']['implementation']['linked']==kit.HELPERS
print('PASS simulated builders, four alternating research and implementation turns, one automatic qualification')
c=flow.read_current()
for bad in [dict(limit=8),dict(changes=0),dict(last_outcome='blocked'),dict(initial_build=c['id']),dict(batch='old')]:
    assert not flow.auto_eligible(r.d|bad,c)
assert not flow.auto_eligible(r.d,c,True)
first=j['plan'][0]
rec={}
image=flow.image_mount(j,first,rec)
reject(lambda:flow.verify_slot(j,rec,first,''))
flow.verify_slot(j,rec,first,'KF CRC16=65536 CRC7_BE=65536 CHECK=bb3d,ea PASS\n')
old=image.read_bytes()
image.write_bytes(b'bad')
reject(lambda:flow.image_mount(j,first,rec))
image.write_bytes(old)
ui('cancel',dict(job=j['id']))
assert ui()['relay']['cycle']['qualification']['state']=='cancelled'
request=qual_args()
ui('turn_qualify',request)
reject(lambda:ui('turn_qualify',request))
j,=lab.book.jobs(True)
assert not j['qualification']['automatic']
ui('cancel',dict(job=j['id']))
reject(lambda:ui('turn_qualify',request))
assert len(lab.book.jobs())==2
print('PASS explicit qualification, tampered image refusal, missing CRC stamp, cancel receipts, stale request and duplicate refusal')
lab.pause('Paused by owner')
wait(lambda:lab.phase=='paused')
C.unreal=lambda:['UnrealEditor']
reopen=C.Lab()
assert reopen.status()['pause_cause']=='owner' and reopen.engine
reject(reopen.resume)
host.GUARD.unlink()
ue=C.Lab()
assert ue.status()['pause_cause']=='unreal'
C.unreal=lambda:[]
still=C.Lab()
assert still.status()['pause_cause']=='unreal' and not still.engine and still.phase=='paused'
assert lab.book.verify()
print('PASS pause cause kept through restart, manual followed by Unreal, automatic followed by closing Unreal')
httpd.shutdown()

