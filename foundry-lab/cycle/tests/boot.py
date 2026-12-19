"""Software smoke boots of the original bundle or a verified native output. No KVM credit."""
import json,os,re,secrets,subprocess,sys
from pathlib import Path
delayed=sys.argv[-1:] == ['--delayed']
if delayed:sys.argv.pop()
if len(sys.argv) not in (3,4) or not __debug__:
    raise SystemExit('Use python3 -B cycle/tests/boot.py DIR_WITH_LAB QEMU_USR [NATIVE_OUT] [--delayed]')
p=Path(sys.argv[1]).resolve()
root=Path(sys.argv[2]).resolve()
q=root/'bin/qemu-system-x86_64'
env=dict(os.environ,LD_LIBRARY_PATH=str(root/'lib/x86_64-linux-gnu'))
sys.path[:0]=['cycle/stage/after/staged/src','ForgeLab/src']
import runner,host
runner.BASE=Path('ForgeLab').resolve()
native=Path(sys.argv[3]).resolve() if len(sys.argv)==4 else None
probe=p/'lab/probe.cpio'
if native:
    import forge_build
    forge_build.PILOT=Path('cycle/stage/after/staged/src/cycle_pilot').resolve()
    manifest=forge_build.evidence(native/'manifest.json',forge_build.types.MANIFEST)
    images=forge_build.verify_build(native,manifest['stage'])['images']
else:
    images=json.loads(Path('ForgeLab/proof/coverage.json').read_text())['images']
assert host.sha(probe)=='166a3bffa1470b3a17ccf716dd2232f7ae066d9f54a63696971c021b08a1a6ea'
if delayed:
    import quiet_boot,tempfile
    quiet_boot.BASE=runner.BASE
    with tempfile.TemporaryDirectory(dir=p) as d:
        data,meta=quiet_boot.build(probe.read_bytes(),Path(d))
    probe=p/'delayed.cpio'
    with probe.open('xb') as f:f.write(data)
    assert host.sha(probe)==meta['probe']
    print('Delay control',meta,flush=True)
for i,arm in enumerate(('reference','candidate','corrected','corrected')):
    tag=secrets.token_hex(12)
    rounds=8 if i==3 else 2
    mb=64 if i==3 else 12
    slot=dict(arm=arm,layer='tcg',cores=2,mib=768,mb=mb,rounds=rounds)
    image=native/'1'/arm/'image.bzImage' if native else p/('lab/'+arm+'.bzImage')
    assert host.sha(image)==images[arm]
    cmd=[str(q),'-L',str(root/'share/qemu'),'-bios',str(root/'share/seabios/bios-256k.bin'),'-nodefaults','-no-user-config','-display','none','-monitor','none','-nic','none','-serial','stdio','-machine','q35','-accel','tcg,thread=single','-icount','shift=2,align=off,sleep=off','-cpu','Nehalem','-smp','2,sockets=1,cores=2,threads=1','-m','768','-no-reboot','-kernel',str(image),'-initrd',str(probe),'-append',f'console=ttyS0,115200 loglevel=7 panic=1 oops=panic rdinit=/init -- {tag} 2 {rounds} {mb}']
    with (p/f'ok-{i}.serial').open('xb') as fd:r=subprocess.run(cmd,env=env,stdout=fd,stderr=subprocess.PIPE,timeout=360)
    r.stdout=(p/f'ok-{i}.serial').read_bytes()
    assert r.returncode==0 and not r.stderr, r.stderr[-400:]
    serial=r.stdout.decode().replace('\r','')
    if native:
        assert len(re.findall(r'KF CRC16=65536 CRC7_BE=65536 CHECK=bb3d,ea PASS$',serial,re.M))==1
        assert serial.count('KF CRC16=')==1
    print(tag,runner.validate(serial,slot,tag),flush=True)
    # Exercise the strict verifier against a real boot. No mutated log is written.
    euler=re.search(r'^KF6_EULER [^\n]*\n',serial,re.M)[0]
    for mutated,expected in (
            (serial.replace(euler,''),'Pi EULER expected once, got 0'),
            (serial.replace(euler,euler*2),'Pi EULER expected once, got 2'),
            (serial.replace(euler,euler.replace('value=3','value=2')),'Pi disagreement EULER')):
        try:runner.validate(mutated,slot,tag)
        except (runner.Fault,ValueError) as e:assert str(e)==expected,str(e)
        else:raise AssertionError('Invalid Euler proof accepted')
    print('PASS missing, duplicate and incorrect Euler rejected',flush=True)
