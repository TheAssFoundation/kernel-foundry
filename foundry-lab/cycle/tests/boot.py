"""Direct emulator baseline exercise. No new-kernel or KVM credit."""
import sys,subprocess,os,secrets,pathlib
from pathlib import Path
if len(sys.argv)!=3:raise SystemExit('Supply a disposable guest bundle directory containing lab/ and the QEMU sysroot usr/ directory.')
p=Path(sys.argv[1]).resolve()
root=Path(sys.argv[2]).resolve()
q=root/'bin/qemu-system-x86_64'
env=dict(os.environ,LD_LIBRARY_PATH=str(root/'lib/x86_64-linux-gnu'))
sys.path[:0]=['cycle/stage/after/staged/src','ForgeLab/src']
import runner,host
runner.BASE=Path('ForgeLab').resolve()
for i,arm in enumerate(('reference','candidate','corrected','corrected')):
    tag=secrets.token_hex(12)
    rounds=8 if i==3 else 2
    mb=64 if i==3 else 12
    slot=dict(arm=arm,layer='tcg',cores=2,mib=768,mb=mb,rounds=rounds)
    image=p/('lab/'+arm+'.bzImage')
    assert host.sha(image)==__import__('json').loads(Path('ForgeLab/proof/coverage.json').read_text())['images'][arm]
    cmd=[str(q),'-L',str(root/'share/qemu'),'-bios',str(root/'share/seabios/bios-256k.bin'),'-nodefaults','-no-user-config','-display','none','-monitor','none','-nic','none','-serial','stdio','-machine','q35','-accel','tcg,thread=single','-icount','shift=2,align=off,sleep=off','-cpu','Nehalem','-smp','2,sockets=1,cores=2,threads=1','-m','768','-no-reboot','-kernel',str(image),'-initrd',str(p/'lab/probe.cpio'),'-append',f'console=ttyS0,115200 loglevel=7 panic=1 oops=panic rdinit=/init -- {tag} 2 {rounds} {mb}']
    with (p/f'ok-{i}.serial').open('xb') as fd:r=subprocess.run(cmd,env=env,stdout=fd,stderr=subprocess.PIPE,timeout=360)
    r.stdout=(p/f'ok-{i}.serial').read_bytes()
    assert r.returncode==0 and not r.stderr, r.stderr[-400:]
    print(tag,runner.validate(r.stdout.decode(),slot,tag),flush=True)
