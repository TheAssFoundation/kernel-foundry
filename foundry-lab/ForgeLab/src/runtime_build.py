"""Create an offline import archive from the pinned build directory and Debian QEMU."""
from archive import cpio
import os, subprocess, re, sys, io, tarfile, gzip, json, hashlib, shutil
from pathlib import Path as P
base=P(__file__).resolve().parents[1]
root=P(sys.argv[1]).resolve()
d=P(sys.argv[2]).resolve()
out=P(sys.argv[3]).resolve()
pre='--check-base' in sys.argv[4:]
q='usr/bin/qemu-system-x86_64'
fw='usr/share/qemu/'
files={p:(root/p).read_bytes() for p in [q,'usr/share/seabios/bios-256k.bin',*[fw+n+'.bin' for n in ['kvmvapic','linuxboot','linuxboot_dma']]]}
files['etc/passwd']=b'root:x:0:0::/:/bin/false\n'
files['etc/group']=b'root:x:0:\n'
deps=subprocess.check_output(['ldd',root/q],env=dict(os.environ,LD_LIBRARY_PATH=str(root/'usr/lib/x86_64-linux-gnu')),text=True)
if 'not found' in deps:raise ValueError(deps)
names=set(['qemu-system-x86','qemu-system-common','qemu-system-data','seabios'])
for line in deps.splitlines():
    m=re.search(r'(/\S+) \(0x',line)
    if m:
        f=P(m[1]);key=('lib64/' if f.name.startswith('ld-linux') else 'lib/x86_64-linux-gnu/')+f.name
        files[key]=f.read_bytes()
        if not pre:
            for p in [str(f),str(f.resolve()),str(f).replace('/lib/','/usr/lib/',1)]:
                name=subprocess.run(['dpkg-query','-S',p],capture_output=True,text=True).stdout.split(':')[0]
                if name and re.fullmatch('[a-z0-9.+-]+',name):
                    names.add(name);break
for arm in ['reference','candidate','corrected']:
    files['lab/'+arm+'.bzImage']=(d/(arm+'.bzImage')).read_bytes()
files['lab/probe.cpio']=(base/'images/probe.cpio').read_bytes()
if not pre:
    outer=gzip.compress(cpio({**files,'init':(base/'images/outer-init').read_bytes()}),compresslevel=2,mtime=0)
    files['lab/outer.cpio.gz']=outer
    files['lab/outer.bzImage']=(d/'outer/arch/x86/boot/bzImage').read_bytes()
    for loc in [P('/usr/share/doc'),root/'usr/share/doc']:
        for p in loc.glob('*/copyright'):
            if p.parent.name in names or loc==root/'usr/share/doc':
                files['usr/share/doc/'+p.parent.name+'/copyright']=p.read_bytes()
    for p in P('/usr/share/common-licenses').glob('*'):
        if p.is_file():files['usr/share/common-licenses/'+p.name]=p.read_bytes()
files['lab/start']=(base/'images/start').read_bytes()
dirs=set(['dev','proc','sys','tmp','run','etc','bin','var','home','root','mnt'])
for k in files:dirs.update(str(x) for x in P(k).parents if str(x)!='.')
sums={p:hashlib.sha256(v).hexdigest() for p,v in sorted(files.items())}
with out.open('wb') as buf,gzip.GzipFile('runtime',mode='wb',fileobj=buf,compresslevel=3,mtime=0) as w,tarfile.open(fileobj=w,mode='w|') as a:
    for k in sorted(dirs):
        t=tarfile.TarInfo(k);t.type=tarfile.DIRTYPE;t.mode=0o755;a.addfile(t)
    for k,data in sorted(files.items()):
        t=tarfile.TarInfo(k);t.size=len(data);t.mode=0o555;a.addfile(t,io.BytesIO(data))
if not pre:
    (base/'proof/rootfs.json').write_text(json.dumps(sums,indent=2)+'\n')
    (base/'proof/runtime.sha256').write_text(hashlib.sha256(out.read_bytes()).hexdigest()+'\n')
print('Created',out,out.stat().st_size,'bytes')
