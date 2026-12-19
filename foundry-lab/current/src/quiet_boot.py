"""One diagnostic retry, with kernel startup and the first guest writes separated in time."""
import hashlib
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
from host import BASE,STORE,sha,demand

PIN='166a3bffa1470b3a17ccf716dd2232f7ae066d9f54a63696971c021b08a1a6ea'
# This fixed program runs only as PID 1 in the guest. execv keeps PID, command
# arguments, environment and console. No output, printk filtering or marker synthesis.
SOURCE=b"""// SPDX-License-Identifier: GPL-2.0-only
#include <unistd.h>
#include <time.h>
int main(int argc, char **argv) {
    struct timespec delay = {2,0};
    if (getpid() != 1 || argc != 5 || nanosleep(&delay, 0)) return 120;
    execv("/original", argv);
    return 121;
}
"""


def digest(buf):
    return hashlib.sha256(buf).hexdigest()


def build(probe,folder):
    demand(sha(BASE/'src/archive.py')=='f0d9fe1aceaccccb17af584e56d999f5b07c09d3194fe1f51d8f8b4f04c65377',
           'Archive helper changed')
    from archive import cpio
    demand(digest(probe)==PIN,'Unexpected diagnostic initramfs')
    # These byte spans belong to the one pinned probe. Reconstruct the entire
    # archive before composing the delayed variant to check every offset and mode.
    original=probe[10064:925024]
    euler=probe[708:9948]
    demand(cpio(dict(init=original,euler=euler))==probe,'Unexpected guest layout')
    dest=folder/'wait'
    subprocess.run(['/usr/bin/gcc','-std=gnu11','-O2','-static','-no-pie','-s',
                    '-Wall','-Wextra','-Werror','-Wl,--build-id=none','-x','c','-','-o',str(dest)],
                   input=SOURCE,cwd=folder,env={'PATH':'/usr/bin','LC_ALL':'C','TMPDIR':str(folder)},
                   capture_output=True,timeout=15,check=True)
    demand(dest.stat().st_size<=2*1024**2,'Unexpected helper size')
    shim=dest.read_bytes()
    image=cpio(dict(init=shim,original=original,euler=euler))
    return image,dict(delay_seconds=2,base=PIN,init=digest(original),euler=digest(euler),
                      source=digest(SOURCE),wait=digest(shim),probe=digest(image))


def prepare(job,rec):
    """Only retry the failed slot with the timing control. Never change subsequent slots."""
    old=job.get('replay_of')
    if not old or job['kind']!='qualification':return None
    failed=[a for a in job['attempts'] if a['tag']==old and a['status']=='failed']
    demand(len(failed)==1,'Missing failed attempt')
    if failed[0]['step']!=rec['step']:return None
    demand(failed[0]['slot']==rec['slot'] and rec['slot']['layer']=='kvm' and
           all(failed[0][k]==rec[k] for k in ('build','kernel','config')),'Qualification retry changed inputs')
    # The immutable bundle is still authoritative. A cache miss or a missing
    # static toolchain may lose the optional delay, never the strict fresh retry.
    archive=BASE/'runtime.tar.gz'
    if not archive.is_file():
        rec['start_control']='Original probe. Local bundle unavailable for delay.'
        return None
    demand(sha(archive)==job['bundle'],'Qualification runtime changed')
    with tarfile.open(archive,'r:gz') as tar:
        entry=tar.getmember('lab/probe.cpio')
        demand(entry.isreg() and entry.size<=2*1024**2,'Unexpected probe member')
        with tar.extractfile(entry) as f:probe=f.read()
    root=STORE/'cycle'
    demand(root.resolve()==root,'Unexpected retry folder')
    try:
        with tempfile.TemporaryDirectory(dir=root,prefix='quiet-') as tmp:
            work=Path(tmp)
            data,meta=build(probe,work)
            dst=root/'retry-probe.cpio'
            with (work/'probe').open('xb') as out:
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
            if os.path.lexists(dst):
                demand(dst.resolve()==dst and dst.is_file() and dst.stat().st_nlink==1 and
                       dst.stat().st_uid==os.getuid(),'Unexpected retry cache file')
            os.replace(work/'probe',dst)
            demand(sha(dst)==meta['probe'],'Retry probe readback failed')
    except (ImportError,FileNotFoundError,subprocess.SubprocessError):
        rec['start_control']='Original probe. Delay helper build unavailable.'
        return None
    rec['start_control']=meta
    return dst
