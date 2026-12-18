import hashlib,zipfile,json,sys,shutil
from pathlib import Path as P
import integrate as i
D=P(__file__).parent.resolve()
def sha(b):return hashlib.sha256(b).hexdigest()
def build():
    src=P('ForgeLab')
    other={}
    for p in (D/'pilot').rglob('*'):
        if p.is_file() and '__pycache__' not in p.parts:other['src/cycle_pilot/'+p.relative_to(D/'pilot').as_posix()]=p.read_bytes()
    other['src/cycle-files.json']=json.dumps({k[16:]:sha(v) for k,v in other.items()},sort_keys=True,indent=2).encode()
    for n in ['cycle.py','forge_build.py']:other['src/'+n]=(D/'src'/n).read_bytes()
    versions={}
    frozen={}
    legacy=D/'legacy/1.1'
    def previous(rel):
        saved=legacy/(rel+'.txt')
        return (saved if saved.exists() else D/rel).read_bytes()
    data={}
    for level in ('before','after'):
        a=P('lab-maint',level)
        for style in ('staged','original'):
            base={};dest=dict(other)
            for name,func in [('src/controller.py',i.controller),('src/turn_packet.py',i.packet),('src/turns.py',i.relay),('assets/index.html',i.page),('src/runner.py',i.runner),('src/inventory.py',i.inventory)]:
                p=a/name
                if name=='assets/index.html':p=a/'assets'/(style+'-turns.html')
                elif name=='src/turns.py':p=P('kf-turns/turns.py')
                elif not p.exists():p=src/name
                base[name]=p.read_bytes()
                dest[name]=func(base[name].decode()).encode()
                if name=='src/turn_packet.py':assert b'cycle.GUIDANCE+' in dest[name]
            same={}
            for name in ('src/host.py','src/owner.py','src/bridge.py','src/journal.py','src/kft738_exchange.py','src/turn_worker.py','proof/runtime.sha256','proof/coverage.json','proof/oracle.json','proof/members.csv','proof/corrected/linked.json'):
                f=a/name
                same[name]=sha((f if f.exists() else src/name).read_bytes())
            def manifest(group):
                values={}
                for k,v in group.items():
                    if k.endswith('.py'):compile(v,k,'exec')
                    values[k]=sha(v);data['files/'+sha(v)]=v
                return values
            # Reconstruct the eight prior manifests before building any upgrade.
            # An unchanged file can be shared. The historical hash below pins all bytes.
            old=dict(dest)
            old['assets/index.html']=i.page(base['assets/index.html'].decode(),legacy=True).encode()
            old['src/forge_build.py']=previous('src/forge_build.py')
            for k in other:
                if k.startswith('src/cycle_pilot/'):old[k]=previous('pilot/'+k[16:])
            old['src/cycle-files.json']=json.dumps({k[16:]:v for k,v in
                manifest(old).items() if k.startswith('src/cycle_pilot/')},sort_keys=True,indent=2).encode()
            old['src/cycle.py']=(D/'legacy/cycle-1.py.txt').read_bytes()
            v11=dict(old)
            for n in ('cycle','turns','turn_packet','reconcile','edit_rules','handoff','retry_guard'):
                k='src/'+n+'.py'
                for group,value in ((dest,(D/k).read_bytes()),(v11,previous(k))):
                    if n=='turn_packet' and level=='before':
                        value=value.replace(b'NOTE_LIMIT=4000',b'NOTE_LIMIT=1600').replace(b'RECEIPT_LIMIT=32768',b'RECEIPT_LIMIT=32000')
                    group[k]=value
            label=level+'-'+style
            for suffix,original,origin in [('-cycle1',old,'Cycle 1'),('',base,'Turns')]:
                v11['src/cycle-origin.json']=json.dumps({'rollback':origin}).encode()
                frozen[label+suffix]=dict(base=manifest(original),new=manifest(v11),same=same)
                newer='-cycle11-v1' if suffix else '-cycle11'
                for key,prior,rollback in [(newer,v11,'Cycle 1.1 from '+origin),(suffix,original,origin)]:
                    dest['src/cycle-origin.json']=json.dumps({'rollback':rollback}).encode()
                    versions[label+key]=dict(base=manifest(prior),new=manifest(dest),same=same)
            for k,v in dest.items():
                p=D/'stage'/level/style/k
                p.parent.mkdir(exist_ok=True,parents=True)
                p.write_bytes(v)
    if sha(json.dumps(frozen,indent=2,sort_keys=True).encode())!='a7d4b7619fee251fd19efbf4d5a7e383885872219709e28fab3c0d4d8ff6d0c6':
        raise ValueError('Cycle 1.1 rollback inputs changed')
    for f in legacy.rglob('*.txt'):
        data['source/'+f.relative_to(D).as_posix()]=f.read_bytes()
    data['source/legacy/cycle-1.py.txt']=(D/'legacy/cycle-1.py.txt').read_bytes()
    data['manifest.json']=json.dumps(versions,indent=2,sort_keys=True).encode()
    data['__main__.py']=(D/'installer.py').read_bytes()
    for f in (D/'tests').glob('*'):
        if f.is_file():data['tests/'+f.name]=f.read_bytes()
    for k in ['README.md','pack.py','integrate.py','panel.html','panel.js','panel.css','test-report.txt']:
        if (D/k).exists():data['source/'+k]=(D/k).read_bytes()
    for k,v in dest.items():data['source/'+k]=v
    data['LICENSE']=P('ForgeLab/LICENSE').read_bytes()
    with zipfile.ZipFile('Foundry-Cycle.zip','w') as z:
        for k,v in sorted(data.items()):
            n=zipfile.ZipInfo(k,(2026,12,18,0,0,0))
            n.external_attr=0o100600<<16
            z.writestr(n,v,compress_type=zipfile.ZIP_DEFLATED,compresslevel=8)
    print('Archive',sha(P('Foundry-Cycle.zip').read_bytes()))
if __name__=='__main__':build()
