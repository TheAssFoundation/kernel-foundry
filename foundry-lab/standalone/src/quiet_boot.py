"""Keep kernel startup, PID 1 and Euler serial output apart on every direct qualification boot."""
import hashlib
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
from host import BASE,STORE,sha,demand

PIN='166a3bffa1470b3a17ccf716dd2232f7ae066d9f54a63696971c021b08a1a6ea'
# Static prelude for PID 1 and its child. execv keeps PID, command
# arguments, environment and console. No output, printk filtering or marker synthesis.
SOURCE=b"""// SPDX-License-Identifier: GPL-2.0-only
#include <unistd.h>
#include <time.h>
#include <termios.h>
#include <errno.h>
#include <string.h>
int main(int argc, char **argv) {
    struct timespec delay = {2,0};
    if (getpid() != 1) {
        if (getppid() != 1 || argc != 1 || strcmp(argv[0], "/euler")) return 122;
        // Wait for PID 1's console output before the original calculation writes.
        while (tcdrain(STDOUT_FILENO) < 0) if (errno != EINTR) return 123;
        execv("/original-euler", argv);
        return 124;
    }
    if (argc != 5 || nanosleep(&delay, 0)) return 120;
    execv("/original", argv);
    return 121;
}
"""


def digest(buf):
    return hashlib.sha256(buf).hexdigest()


def build(probe,folder,long_run=False):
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
    # Shutdown printk can interrupt the last round before the UART drains.
    # This is a separately measured guest init, not the stock Debian binary.
    source=(BASE/'guest/init.c').read_bytes()
    demand(digest(source)=='dde8ccd1c3e967681f5dca72b89ed437ce6bf40f78197b385f83a4a3a8f77449','Guest init source changed')
    if long_run:
        import endurance
        source=endurance.instrument(source)
    reboot=b'    reboot(RB_AUTOBOOT);'
    demand(source.count(reboot)==1,'Unexpected reboot sequence')
    patched=source.replace(reboot,b'    while (tcdrain(STDOUT_FILENO) < 0) if (errno != EINTR) _exit(125);\n'+reboot)
    init=folder/'init'
    subprocess.run(['/usr/bin/gcc','-std=gnu11','-O2','-static','-no-pie','-s',
                    '-Wall','-Wextra','-Werror','-Wl,--build-id=none','-x','c','-','-o',str(init)],
                   input=patched,cwd=folder,env={'PATH':'/usr/bin','LC_ALL':'C','TMPDIR':str(folder)},
                   capture_output=True,timeout=15,check=True)
    drained=init.read_bytes()
    image=cpio({'init':shim,'original':drained,'euler':shim,'original-euler':euler})
    return image,dict(delay_seconds=2,serial_drain=True,shutdown_drain=True,base=PIN,stock_init=digest(original),
                      init_source=digest(patched),init=digest(drained),euler=digest(euler),
                      source=digest(SOURCE),wait=digest(shim),probe=digest(image))


def prepare(job,rec):
    """Use the same console control for all arms, including first attempts."""
    old=job.get('replay_of')
    if job['kind'] not in ('qualification','endurance'):return None
    demand(rec['slot']['layer']=='kvm','Unexpected qualification mode')
    if old:
        failed=[a for a in job['attempts'] if a['tag']==old and a['status']=='failed']
        demand(len(failed)==1,'Missing failed attempt')
        if failed[0]['step']==rec['step']:
            demand(failed[0]['slot']==rec['slot'] and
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
            data,meta=build(probe,work,job['kind']=='endurance')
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
