"""Offline TCG diagnostic. Run in a disposable Linux x86-64 workspace with the original extracted Foundry Lab runtime. Never a distribution or speed test."""
import os,sys,json,hashlib,secrets,time,datetime,subprocess,importlib.util
from pathlib import Path
from datetime import timezone
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def utc():return datetime.datetime.now(timezone.utc).isoformat()
def write(path,obj):
    with path.open('x') as f:
        json.dump(obj,f,indent=2); f.write('\n'); f.flush();os.fsync(f.fileno())
def main():
    lab,rt,dest=[Path(x).resolve() for x in sys.argv[1:]]
    data=json.loads((Path(__file__).resolve().parents[1]/'records/diagnostic/coverage.json').read_text())
    sha=digest(lab/'runtime.tar.gz')
    if sha!='636db359b2c64ccaa62daea6b2b379c321505f35637ac62d5c284ee240c8b635':raise ValueError('wrong runtime')
    sys.path.insert(0,str(lab/'src'))
    import runner
    q=['lib64/ld-linux-x86-64.so.2','--library-path','lib/x86_64-linux-gnu','usr/bin/qemu-system-x86_64']
    for arm,h in data['images'].items():
        if digest(rt/'lab'/(arm+'.bzImage'))!=h:raise ValueError(arm)
    manifest=json.loads((Path(__file__).resolve().parents[1]/'records/diagnostic/rootfs.json').read_text())
    for path,h in manifest.items():
        if digest(rt/path)!=h:raise ValueError('runtime member '+path)
    if digest(rt/'lab/probe.cpio')!=manifest['lab/probe.cpio'] or digest(lab/'proof/kernel.config')!=data['config']:raise ValueError('probe/config')
    out=dest;out.mkdir(exist_ok=True,parents=True)
    plan=[]
    for arm in ['reference','candidate','corrected','corrected','candidate','reference']:
        plan.append(dict(arm=arm,layer='tcg',cores=2,rounds=8,mib=768,mb=32))
    write(out/'plan.json',dict(at=utc(),runtime=sha,initramfs=manifest["lab/probe.cpio"],kernel=data,plan=plan,accelerator='TCG single thread',performance=False,qemu=subprocess.check_output(q+['--version'],cwd=rt,text=True).splitlines()[0],source='Extracted diagnostic runtime in an isolated workspace. No Podman or host KVM.'))
    for i,slot in enumerate(plan,1):
        tag=secrets.token_hex(12); arm=slot['arm'];stem=f'{i:02}-{arm}';log=out/(stem+'.serial')
        argv=q+['-L','usr/share/qemu','-bios','usr/share/seabios/bios-256k.bin','-nodefaults','-no-user-config','-display','none','-monitor','none','-nic','none','-serial','stdio','-machine','q35','-accel','tcg,thread=single','-icount','shift=2,align=off,sleep=off','-cpu','Nehalem','-smp','2,sockets=1,cores=2,threads=1','-m','768','-kernel','lab/'+arm+'.bzImage','-initrd','lab/probe.cpio','-no-reboot','-append','console=ttyS0,115200 loglevel=7 panic=1 oops=panic rdinit=/init -- '+tag+' 2 8 32']
        row=dict(start=utc(),slot=slot,tag=tag,argv=argv,image_sha256=data['images'][arm],log=log.name)
        write(out/(stem+'.start.json'),row)
        try:
            with log.open('xb') as f:
                p=subprocess.run(argv,cwd=rt,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,timeout=300,env={'HOME':'/tmp','LC_ALL':'C','PATH':'/usr/bin:/bin'})
            row.update(exit_code=p.returncode,log_sha256=digest(log))
            if p.returncode:raise ValueError('QEMU failed')
            row['result']=runner.validate(log.read_bytes().decode(),slot,tag)
            print(stem,row['result'],flush=True)
        except Exception as ex:
            row['failure']=str(ex);raise
        finally:
            row['end']=utc();write(out/(stem+'.json'),row)
if __name__=='__main__':main()
