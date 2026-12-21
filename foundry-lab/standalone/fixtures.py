"""Disposable test only. Exercise controller state transitions with synthetic serial records."""
import sys,os,json,time,hashlib
from pathlib import Path
assert __file__=='/fixtures.py' and Path('/test.py').is_file() and not Path('/dev/kvm').exists()
sys.path.insert(0,str(Path.cwd()))
import sweep,controller,runner,cycle,turn_worker,host,boot_diagnostics,turns
from unittest.mock import patch


def boot(slot,tag,stop,progress,a,job):
    spec=job['qualification'];arm=slot['arm'];n=slot['cores'];r=slot['rounds'];width=11 if arm=='corrected' else 2
    a.update(kernel=spec['images'][arm],build=spec['build'],config=spec['config'],exit=0,forced_stop=False)
    oracle=json.loads((host.BASE/'proof/oracle.json').read_text());pi=oracle['pi'];digits=pi.ljust(217,'0');checksum=0
    for digit in digits:checksum=(checksum*31+int(digit))%1000003
    value=f'KF6_EULER pid=2 terms=1 units=1 value={digits} checksum={checksum}'
    mode=Path('/tmp/mode').read_text()
    if mode=='slow':
        if stop.wait(8):raise runner.Interrupted()
        raise AssertionError('Pause missing')
    if mode=='wrong' and a['step']==1:value=value.replace('value=3','value=2')
    if mode=='failure' and a['step']==1:value='malformed test fragment'
    lines=['[    0.001] Run /init as init process',f'FOUNDRY_TIMING calls=786432 digest={oracle["digest"]} ns=1 width={width}',
           'FOUNDRY: int_pow=65536 int_sqrt=65536 num_digits=65536 upstream_vectors=30 PASS',
           f'KF BEGIN tag={tag} pid=1 release=7.3.8-kf-pair cpus={n} usable=99999999999',
           f'KF6_MACHIN value={pi}','KF6_MACHIN_DONE',f'KF6_BBP value={pi}',value,'KF6_EULER_DONE','KF CHILD /euler code=0 signal=0',
           'KF CRC16=65536 CRC7_BE=65536 CHECK=bb3d,ea PASS']
    if 'lcm' in spec['helpers']:lines.insert(1,'KF LCM=2048 LCM_NOT_ZERO=2048 PASS')
    lines.extend(f'KF ROUND tag={tag} round={i+1} of={r} workers={n} mib={n*slot["mb"]} atomic={32768*n}' for i in range(r))
    lines.extend(['KF TAINT value=0',f'KF SUMMARY tag={tag} status=0 errors=0 warnings=0',f'KF RESTART tag={tag}','reboot: Restarting system'])
    if mode=='pit' and a['step']==3 and len(job['attempts'])<=4:
        a['command']=['simulated-guest']
        lines=lines[:next(i for i,l in enumerate(lines) if l.startswith('KF BEGIN'))+1]+[
          'KF KMSG 4,109,36000,-;tsc: Unable to calibrate against PIT',
          f'KF SUMMARY tag={tag} status=1 errors=0 warnings=1',f'KF RESTART tag={tag}','reboot: Restarting system']
    if 'clock' in job:
        a['clock']=job['clock']
        sweep.guest_clock.mount(job['clock_dir'],a['clock'])
        lines.insert(0,'Command line: tsc_early_khz=4000000')
    serial='\n'.join(lines)+'\n';(host.STORE/'logs'/(tag+'.log')).write_text(serial)
    a['sha256']=host.sha(host.STORE/'logs'/(tag+'.log'))
    if job.get('frozen'):cycle.image_mount(job,slot,a)
    result=runner.validate(serial,slot,tag,None);proof=boot_diagnostics.inspect_serial(serial,tag,slot)
    host.demand(proof['kind']=='recorded' and proof['checksum']=='consistent','Invalid synthetic record')
    result.update(build=a['build'],image=a['kernel']);return result


def unavailable(*args,**kwargs):raise AssertionError('Model path was reached')

if __name__=='__main__':
    original_reply=controller.HTTP.reply
    def diagnostics(self,code,v):
        if code==400:print("Fixture refusal",str(v.get("error",""))[:130],file=sys.stderr)
        return original_reply(self,code,v)
    controller.HTTP.reply=diagnostics
    original=host.resources
    def caps():return dict(original(),kvm=True)
    with patch.object(sweep.guest_clock,'frequency',return_value=4000000),patch.object(sweep,'resources',caps),patch.object(controller,'resources',caps),patch.object(cycle,'resources',caps),patch.object(runner,'execute',boot),patch.object(turn_worker,'agent_call',unavailable),patch.object(turn_worker,'locate',lambda actor:''):
        controller.serve()
