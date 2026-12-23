"""Build a private application tree from the verified 1.8.2 before-staged +181 layout."""
from pathlib import Path
import hashlib,json,shutil,sys,os,re
HERE=Path(__file__).resolve().parent

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def build(base,dest):
    base=base.resolve(strict=True)
    if dest.exists() or dest.is_symlink():raise ValueError('Choose a new staging directory')
    for name,h in json.loads((HERE/'base.json').read_text()).items():
        p=base/name
        if p.resolve()!=p or sha(p)!=h:raise ValueError('Unexpected 1.8.2 input '+name)
    dest.mkdir(mode=0o700,parents=True)
    for name in ('LICENSE','runtime.tar.gz','proof','guest','src','assets'):
        p=base/name
        if p.is_symlink():raise ValueError('Linked input '+name)
        if p.is_dir():shutil.copytree(p,dest/name,symlinks=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc','kft738_files.py'))
        else:shutil.copy2(p,dest/name)
    if any(p.is_symlink() for p in dest.rglob('*')):raise ValueError('Unexpected symlink in build')
    for name in ['assets/index.html','assets/mark.svg',*[str(p.relative_to(HERE)) for p in (HERE/'src').glob('*.py')]]:
        shutil.copy2(HERE/name,dest/name)
    shutil.copy2(HERE/'map_inventory.py',dest/'src/linkmap.py')
    src=dest/'src';adapter=src/'kft738_exchange.py';worker=src/'turn_worker.py'
    sys.path.insert(0,str(HERE/'src'))
    import expansion
    expansion.extend_verifier(src)
    pins={n:sha(src/n) for n in ['bridge.py','host.py','journal.py','owner.py']}
    text=adapter.read_text();adapter.write_text(text[:text.index('PIN=')]+'PIN='+repr(pins)+'\n'+text[text.index('ACTIONS='):])
    worker.write_text(re.sub(r"(?m)^PIN='[0-9a-f]{64}'$",f"PIN='{sha(adapter)}'",worker.read_text()))
    for file in src.glob('*.py'):compile(file.read_bytes(),str(file),'exec')
    manifest={'version':'1.11.10','base':'1.8.2','files':{str(p.relative_to(dest)):sha(p) for p in sorted(dest.rglob('*')) if p.is_file()}}
    (dest/'standalone.json').write_text(json.dumps(manifest,sort_keys=True,indent=2)+'\n')
    print('Staged',len(manifest['files']),'files',sha(dest/'standalone.json'))
if __name__=='__main__':
    os.umask(0o077);build(Path(sys.argv[2]) if len(sys.argv)>2 else Path.home()/'.local/share/foundry-lab',Path(sys.argv[1]))
