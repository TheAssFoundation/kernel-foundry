# SPDX-License-Identifier: GPL-2.0-only
"""Run the packaged stage 5 recipe without submitting a turn or changing the lab."""
from contextlib import contextmanager
import base64
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

HERE = Path(__file__).resolve().parent
CYCLE = HERE.parent
STAGED = CYCLE / 'stage/after/staged'
if __name__ == '__main__':
    sys.path[:0] = list(map(str, (CYCLE, CYCLE/'src', CYCLE.parent/'ForgeLab/src', STAGED/'src')))
import forge_build as kit
import installer

class Check:
    """Only read controller state. Keep cancellation and container IDs local."""
    def __init__(self):
        self.lab = self
        self.pending = set()
        self.cancel = threading.Event()
        self.lock = threading.Lock()
        self.next_read = 0

    def guard(self, _head):
        kit.demand(not installer.GUARD.exists(), 'Lab paused. Stopping the release test.')
        if time.monotonic() >= self.next_read:
            s = installer.read_status()
            kit.demand(s['phase']=='open' and s['coverage']['promotion']=='HOLD',
                       'Release tests require an idle, open lab with promotion held')
            kit.demand(not kit.unreal(), 'Unreal is active. Stopping the release test.')
            self.next_read = time.monotonic()+2

    def save(self, message):
        print(message, flush=True)

    def pause(self, reason):
        raise RuntimeError(reason)

def test_command(work, caps, tag, source, toolchain):
    cmd = kit.command(work, work/'pilot', 5, tag, caps, source, toolchain)
    # Run the exact production command first. Its stdout carries the tar archive.
    # Run both independent power tests before leaving the same restricted container.
    checks = work/'empty-root/checks'
    checks.mkdir()
    shutil.copyfile(HERE/'power.sh',checks/'power.sh')
    (checks/'run.sh').write_text('''set -euo pipefail
"$@"
exec 1>&2
export HOME=/work/tmp TMPDIR=/work/tmp
for trial in 1 2; do
    bash /checks/power.sh /work/linux-7.3.8 "/work/out/$trial"
done
''')
    i = cmd.index('--rootfs') + 2
    kit.demand(cmd[i]=='/usr/bin/python3','Unexpected builder entry point')
    return cmd[:i]+['/bin/bash','/checks/run.sh']+cmd[i:]

def collect(work, report):
    log = work/'build.log'
    if not log.is_file():return
    with log.open('rb') as stream:
        stream.seek(max(0,log.stat().st_size-32*1024**2))
        lines = stream.read(32*1024**2).decode(errors='replace').splitlines()
    for line in lines:
        if line.startswith('KF_OBJECT_PAIR '):
            report['disagreement'] = json.loads(base64.b64decode(line.split()[1],validate=True))
        elif line.startswith(('Reader ','candidate PASS int_pow ','corrected PASS int_pow ')):
            report.setdefault('controls',[]).append(line[:320])
    report['build_log_sha256'] = kit.sha(log)

def trial(work, report):
    monitor = Check()
    monitor.guard(None)
    # STORE points only at the expendable tree. The input locator still uses the
    # owner's original read-only archive paths. There is no live worker marker.
    kit.STORE = work
    (work/'logs').mkdir()
    caps = kit.preflight()
    source = kit.inputs()
    kit.demand(kit.sha(source)==kit.PIN,'Linux source digest mismatch')
    shutil.copytree(kit.PILOT,work/'pilot',ignore=shutil.ignore_patterns('__pycache__'))
    recipe = kit.version()
    kit.demand(kit.hashval(kit.pilot_hashes(work/'pilot'))==recipe,'Pilot copy differs')
    report.update(pilot=recipe,source=kit.PIN)
    tag = os.urandom(12).hex()
    cmd = test_command(work, caps, tag, source, kit.toolchain())
    try:
        result = kit.run_build(monitor,work,5,None,cmd,tag)
    finally:
        collect(work,report)
    kit.demand([v.split()[0] for v in report.get('controls',[]) if 'PASS int_pow ' in v]
               == ['candidate','corrected']*2,
               'Missing independent Kbuild power comparison')
    kit.demand(kit.version()==recipe==kit.hashval(kit.pilot_hashes(work/'pilot')),'Pilot changed')
    report.update(reader=result['reader'],evidence=result['objcheck'],images=result['images'])
    proc = subprocess.run([sys.executable,'-I','-B',HERE/'build_report.py',kit.PILOT,'0','full','5'],
              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,cwd=work,timeout=300,
              env=dict(os.environ,LC_ALL='C'))
    report['details'] = proc.stdout[-16000:]
    kit.demand(proc.returncode==0,'Recheck of saved disassemblies failed · '+proc.stdout[-220:].strip())
    kit.demand(sum(x.startswith('Agreed ') for x in proc.stdout.splitlines())==10,
               'Missing trial evidence in stage 5 report')
    monitor.next_read = 0
    monitor.guard(None)
    print(proc.stdout, end='')

def stop(*_args):
    raise KeyboardInterrupt

def main():
    kit.demand(os.getuid()!=0,'Use your desktop account')
    os.umask(0o077)
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGHUP,stop)
    kit.demand((STAGED/'src/cycle-files.json').is_file(),'Run verify.py before the isolated release test')
    kit.BASE = STAGED
    kit.PILOT = CYCLE/'pilot'
    root = Path.home()/'.local/state/foundry-checks'
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    kit.demand(root.resolve()==root and root.stat().st_uid==os.getuid() and not root.stat().st_mode&0o077,
               'Use a private foundry-checks directory')
    with release_lock(root):
        report = dict(promotion='HOLD',qualification_credit=False,status='HOLD',stage=5)
        dest = root/('stage5-'+str(time.time_ns())+'.json')
        print('Private release test ·',dest,flush=True)
        try:
            with tempfile.TemporaryDirectory(prefix='build-',dir=root) as tmp:
                trial(Path(tmp),report)
            report['status']='PASS'
        except (Exception,KeyboardInterrupt) as exc:
            report['reason']=(str(exc) or 'Cancelled')[:500]
            raise
        finally:
            kit.atomic(dest,kit.encode(report)+'\n')
            kit.atomic(root/'latest.json',kit.encode(dict(name=dest.name,sha256=kit.sha(dest))))
        print('PASS · stage 5 · both trials, all three arms · promotion HOLD')

@contextmanager
def release_lock(root):
    handle=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(handle)
        raise ValueError('An independent release test is running') from None
    try:yield
    finally:os.close(handle)

if __name__=='__main__':
    try:main()
    except (Exception,KeyboardInterrupt) as exc:
        raise SystemExit('HOLD · '+(str(exc) or 'Cancelled'))
