"""Supply the direct guest's default KVM clock rate to early x86 calibration."""
import fcntl,os,re,subprocess,tempfile
from host import BASE,demand,sha

SOURCE='f2911c64eb55b54f5dc152a5c667fae2e88c78d187eea159fbf2a2459c07ca98'

def frequency():
    # Linux KVM_GET_API_VERSION, CREATE_VM, CREATE_VCPU, GET_TSC_KHZ.
    with open('/dev/kvm','rb+',buffering=0) as k:
        demand(fcntl.ioctl(k,0xae00)==12,'KVM ABI mismatch')
        vm=fcntl.ioctl(k,0xae01,0)
        try:
            cpu=fcntl.ioctl(vm,0xae41,0)
            try:return fcntl.ioctl(cpu,0xaea3,0)
            finally:os.close(cpu)
        finally:os.close(vm)

def prepare(directory):
    source=BASE/'guest/start.c'
    demand(sha(source)==SOURCE,'Guest launcher changed')
    khz=frequency();demand(khz>0 and khz==frequency(),'Inconsistent virtual TSC')
    text=source.read_text();anchor='loglevel=7 panic=1'
    demand(text.count(anchor)==1,'Unexpected boot arguments')
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        from pathlib import Path
        src=Path(tmp)/'start.c';exe=Path(tmp)/'start'
        src.write_text(text.replace(anchor,f'loglevel=7 tsc_early_khz={khz} panic=1'))
        subprocess.run(['/usr/bin/gcc','-static','-O2','-Wall','-Wextra','-Werror','-std=gnu11','-no-pie',src,'-o',exe],check=True,timeout=30,env={'PATH':'/usr/bin'})
        result=dict(khz=khz,source=SOURCE,launcher=sha(exe))
        os.replace(exe,directory/'start')
        return result

def mount(directory,clock):
    exe=directory/'start'
    demand(exe.resolve()==exe and exe.stat().st_nlink==1 and sha(exe)==clock['launcher'] and clock['source']==SOURCE,'Launcher drift')
    demand(clock['khz']==frequency()>0,'Virtual clock changed')
    return exe

def verify(clock,text):
    args=re.findall(r'^.*?Command line: (.*)$',text,re.M)
    demand(len(args)==1 and [s for s in args[0].split() if s.startswith('tsc_early_khz=')]==['tsc_early_khz='+str(clock['khz'])],'Guest clock argument mismatch')
