"""Optional read-only testing root for the original Foundry Lab 1.0 file adapter."""
from pathlib import Path
import os,sys,subprocess,time,json,tempfile,fcntl
import track as t
from lab import BASE,HOME,GUARD,LAB_HASH,rpc
from check import need,read,BUNDLE
ROOT=HOME/'.local/state/foundry-lab/KernelFoundryTesting'
CFG=BASE/'lab-proxy.json'
COPY=BASE/'lab-proxy.pre-kft738.json'
ADAPTER=BASE/'src/kft738_files.py'
SRC=b"""from pathlib import Path
import bridge
root=Path.home()/'.local/state/foundry-lab/KernelFoundryTesting'
if not root.is_dir() or root.resolve()!=root:
    raise SystemExit('Testing folder missing or redirected')
bridge.SCOPES=[*bridge.SCOPES,root]
bridge.main()
"""
def new(f,b):
    with f.open('xb') as w:w.write(b);w.flush();os.fsync(w.fileno())
    t.fsdir(f.parent)
def change(old,newbytes):
    need(CFG.read_bytes()==old,'Proxy settings changed during install.')
    with tempfile.NamedTemporaryFile(dir=BASE,delete=False) as f:
        f.write(newbytes);f.flush();os.fsync(f.fileno())
    os.replace(f.name,CFG);t.fsdir(BASE)
def idle():
    need(not GUARD.exists(),'Paused. The owner controls resume.')
    s=rpc('status')
    need(s['phase']=='open' and s['mcp'] and not s['engine'] and not s['guard'] and not s['worker'] and not s['queue'] and not s['error'] and s['bundle']==BUNDLE,'Controller paused, busy, unavailable or changed. No restart while work is active.')
def restart():
    need(not GUARD.exists(),'Paused. Proxy restart skipped.')
    subprocess.run(['/usr/bin/systemctl','--user','try-restart','foundry-mcp.service'],timeout=35,check=True)
def deps():
    need(ROOT.resolve()==ROOT and ROOT.is_dir() and t.P==ROOT,'Unexpected test directory.')
    for k,h in (LAB_HASH|{'owner.py':'579ecca2089e3c0dfcf6cc9f8a1cf77ba538f8260fa5e9fc863ba2d5d58b21f9','journal.py':'9ce5ab7024113d80e5ce37cd806afd134639c10c62bc403f3b8a447176b3fbfe'}).items():
        f=BASE/'src'/k
        need(f.is_file() and f.resolve()==f and t.digest(f)==h,'Adapter version differs '+k)
    for f in [CFG,COPY,ADAPTER]:
        need(f.resolve()==f and not f.is_symlink(),'Unexpected path '+str(f))
    sys.path.insert(0,str(BASE/'src'))
    import owner
    return owner
def confirm(owner,enable):
    origin=owner.ORIGINS[1]
    def ask(k,args):
        a=owner.probe(origin=origin,call=('foundry.'+k,args))
        need(not a.get('isError'),'Read-only probe failed '+k)
        return a['content'][0]['text']
    roots=ask('list_allowed_directories',{})
    lines={s.strip() for s in roots.splitlines() if s.strip().startswith('/')}
    expected=set(map(str,owner.SCOPES))|({str(ROOT)} if enable else set())
    need(lines==expected,'Unexpected filesystem roots. Review the file adapter.')
    if enable:
        need(t.HEAD.read_text().strip() in ask('read_text_file',{'path':str(t.HEAD)}),'Ledger read-back differs')
        need('Kernel Foundry testing' in ask('read_text_file',{'path':str(t.P/'README.md')}),'Checklist read-back failed')
    need(owner.probe()==16,'Unexpected tool inventory')
    return True
def apply(enable):
    with t.lock('.access.lock'):
        with t.lock():t.rows_checked()
        o=deps()
        idle()
        old=CFG.read_bytes();actual=json.loads(old);stock=o.config()
        variant=o.config();variant['mcpServers']['foundry']['args'][-2]=str(ADAPTER)
        need(actual in (stock,variant),'Different proxy configuration. Existing settings retained.')
        if actual==variant:
            need(ADAPTER.is_file() and ADAPTER.read_bytes()==SRC and COPY.is_file() and read(COPY)==stock,'Prior configuration unavailable or changed.')
        if (actual==variant)==enable:
            confirm(o,enable)
            print('Read-only access already in the requested state.');return
        if enable:
            if not COPY.exists():new(COPY,old)
            need(COPY.read_bytes()==old,'Backup differs. Existing files retained.')
            if not ADAPTER.exists():new(ADAPTER,SRC)
            need(ADAPTER.read_bytes()==SRC,'Existing file adapter differs.')
            target=o.encode(variant).encode()
        else:
            target=COPY.read_bytes()
        idle()
        # The same gate used by the desktop adapter. Never interrupt an active tool call.
        gate=HOME/'.local/state/foundry-lab/gate'
        need(gate.is_file() and not gate.is_symlink(),'Missing local call gate')
        with gate.open('ab') as f:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            need(not GUARD.exists(),'Paused. No change.')
            change(old,target)
        try:
            restart()
            o.wait_for(lambda:confirm(o,enable),35)
        except BaseException as err:
            change(target,old)
            if not GUARD.exists():
                try:
                    restart()
                    o.wait_for(lambda:confirm(o,not enable),30)
                except Exception as e:
                    raise RuntimeError('Prior config restored on disk. Check the MCP service. '+str(e)) from err
            raise RuntimeError('Read-back failed. Prior config restored. '+str(err)) from err
        print('Typing and job permissions unchanged. Read-only testing folder',('added and verified' if enable else 'removed and verified'),flush=True)
if __name__=='__main__':
    os.umask(0o077)
    try:
        need(sys.argv[1:] in (['enable'],['disable']),'Choose enable or disable.')
        apply(sys.argv[1]=='enable')
    except Exception as e:sys.exit('Access change stopped · '+str(e))
