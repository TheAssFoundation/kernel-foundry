"""Copy the managed evidence tree to the owner. Never overwrite owner edits."""
import os,sys,json,tempfile
from pathlib import Path
import track as t
from check import need,sha,read
P=t.P
MASTER=Path.home()/'.local/state/foundry-lab/KernelFoundryTesting'
OWNER=Path.home()/'Documents/KernelFoundryTesting'
EXT='Kernel_Foundry_Extended_Testing_Handoff.md'
STATE=P/'.documents-index'
def directory(d):
    need(not d.is_symlink() and d.resolve()==d,'Redirected mirror directory '+str(d))
    d.mkdir(mode=0o700,exist_ok=True)
def sync():
    if P!=MASTER:return
    directory(OWNER.parent);directory(OWNER);directory(OWNER/'completed')
    need(not STATE.is_symlink(),'redirected index')
    index=read(STATE) if STATE.exists() else {}
    result=dict(index)
    # Only files from the fixed packet, ledger-referenced receipts and explicit return packets.
    names=set(read(P/'baseline.json'))|{'baseline.json','ledger.head','ledger.jsonl','README.md'}
    for row in (P/'ledger.jsonl').read_text().splitlines():
        names.update(x['path'] for x in json.loads(row)['artifacts'])
    if (P/'completed'/t.HAND).exists():
        names.discard(t.HAND);names.add('completed/'+t.HAND)
    for d in ('local/jobs','local/events','local/posted','history/views'):
        for u in (P/d).rglob('*'):
            if u.is_file() and not u.is_symlink():names.add(str(u.relative_to(P)))
    names.update(x.name for x in P.glob('KFT-RETURN-*.zip'))
    clashes=[]
    for name in sorted(names,key=lambda n:(n in ('README.md','ledger.head'),n)):
        src=t.safe(Path(name));need(src.is_file(),'missing copy source '+name)
        dst=OWNER/name
        for parent in reversed(Path(name).parents):
            if str(parent)!='.':directory(OWNER/parent)
        h=t.digest(src)
        if dst.is_symlink() or (dst.exists() and not dst.is_file()):clashes.append(name);continue
        if dst.is_file():
            old=t.digest(dst)
            if old==h:result[name]=h;continue
            if old!=index.get(name) or name==EXT:
                clashes.append(name);continue
        with tempfile.NamedTemporaryFile(dir=dst.parent,delete=False) as f:
            f.write(src.read_bytes());f.flush();os.fsync(f.fileno())
        tmp=Path(f.name)
        try:
            need(t.digest(tmp)==h,'copy changed '+name)
            if dst.exists():
                need(not dst.is_symlink() and t.digest(dst)==index.get(name),'owner edit '+name)
                os.replace(tmp,dst)
            else:os.link(tmp,dst)
            t.fsdir(dst.parent)
        finally:tmp.unlink(missing_ok=True)
        result[name]=h
    if 'completed/'+t.HAND in names and 'completed/'+t.HAND not in clashes:
        prev=OWNER/t.HAND
        if prev.is_file() and not prev.is_symlink() and t.digest(prev)==index.get(t.HAND)==t.digest(OWNER/'completed'/t.HAND):
            prev.unlink();t.fsdir(OWNER);result.pop(t.HAND,None)
    if result!=index:t.write(STATE,t.canon(result),True)
    if clashes:
        print('Preserved owner files with different contents · '+', '.join(clashes[:15])+' · use the working copies at '+str(P),file=sys.stderr)
        return False
    return True
if __name__=='__main__':
    os.umask(0o077)
    with t.lock():t.rows_checked();ok=sync()
    print('Owner copy',OWNER)
    if not ok:sys.exit(2)
