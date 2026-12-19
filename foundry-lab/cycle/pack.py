import base64,hashlib,zipfile,json,sys,shutil,tempfile
from pathlib import Path as P
import integrate as i
D=P(__file__).parent.resolve()
def sha(b):return hashlib.sha256(b).hexdigest()
def assemble(candidate):
    src=P('ForgeLab')
    other={}
    for p in (D/'pilot').rglob('*'):
        if p.is_file() and '__pycache__' not in p.parts:other['src/cycle_pilot/'+p.relative_to(D/'pilot').as_posix()]=p.read_bytes()
    other['src/cycle-files.json']=json.dumps({k[16:]:sha(v) for k,v in other.items()},sort_keys=True,indent=2).encode()
    for n in ['cycle.py','forge_build.py']:other['src/'+n]=(D/'src'/n).read_bytes()
    icon=base64.b64encode((src/'assets/mark.svg').read_bytes()).decode('ascii')
    favicon=f'<link rel="icon" type="image/svg+xml" sizes="any" href="data:image/svg+xml;base64,{icon}">'
    versions={}
    frozen16={}
    frozen15={}
    frozen14={}
    frozen133={}
    frozen132={}
    frozen131={}
    frozen={}
    frozen12={}
    frozen13={}
    legacy=D/'legacy'
    def previous(rel,revision='1.1'):
        for version in ('1.1','1.2','1.3','1.3.3','1.4','1.5','1.6'):
            saved=legacy/version/(rel+'.txt')
            if version>=revision and saved.exists():
                return saved.read_bytes()
        return (D/rel).read_bytes()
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
                    values[k]=digest=sha(v)
                    if k.endswith('.py') and 'files/'+digest not in data:compile(v,k,'exec')
                    data['files/'+digest]=v
                return values
            # Reconstruct the exact earlier releases, including every rollback origin.
            # An unchanged file can be shared. The historical hash below pins all bytes.
            pilot16={k:v for k,v in dest.items() if k.startswith('src/cycle_pilot/') or k=='src/cycle-files.json'}
            del dest['src/cycle_pilot/foundry_objcheck.rs']
            for name in ('audit.py','recipe.sh'):
                dest['src/cycle_pilot/'+name]=previous('pilot/'+name,'1.5')
            dest['src/cycle-files.json']=json.dumps({k[16:]:sha(v) for k,v in dest.items()
                if k.startswith('src/cycle_pilot/')},sort_keys=True,indent=2).encode()
            v12=dict(dest)
            for new in ('recipe.sh','build_log.py'):
                del v12['src/cycle_pilot/'+new]
            v12['src/forge_build.py']=previous('src/forge_build.py','1.2')
            for k in v12:
                if k.startswith('src/cycle_pilot/'):v12[k]=previous('pilot/'+k[16:],'1.2')
            v12['src/cycle-files.json']=json.dumps({k[16:]:sha(v) for k,v in v12.items()
                if k.startswith('src/cycle_pilot/')},sort_keys=True,indent=2).encode()
            old=dict(v12)
            old['assets/index.html']=i.page(base['assets/index.html'].decode(),legacy=True).encode()
            old['src/forge_build.py']=previous('src/forge_build.py')
            for k in old:
                if k.startswith('src/cycle_pilot/'):old[k]=previous('pilot/'+k[16:])
            old['src/cycle-files.json']=json.dumps({k[16:]:sha(v) for k,v in old.items()
                if k.startswith('src/cycle_pilot/')},sort_keys=True,indent=2).encode()
            old['src/cycle.py']=(D/'legacy/cycle-1.py.txt').read_bytes()
            v11=dict(old)
            for n in ('cycle','turns','turn_packet','reconcile','edit_rules','handoff','retry_guard'):
                k='src/'+n+'.py'
                for group,value in ((dest,previous(k,'1.6')),(v12,previous(k,'1.2')),(v11,previous(k))):
                    if n=='turn_packet' and level=='before':
                        value=value.replace(b'NOTE_LIMIT=4000',b'NOTE_LIMIT=1600').replace(b'RECEIPT_LIMIT=32768',b'RECEIPT_LIMIT=32000')
                    group[k]=value
            v14=dict(dest)
            v14['src/reconcile.py']=previous('src/reconcile.py','1.5')
            for name in ('cycle','turn_packet','turn_evidence','retry_guard','forge_build'):
                key='src/'+name+'.py'
                value=previous(key,'1.4')
                if name=='turn_packet' and level=='before':
                    value=value.replace(b'NOTE_LIMIT=4000',b'NOTE_LIMIT=1600').replace(b'RECEIPT_LIMIT=32768',b'RECEIPT_LIMIT=32000')
                v14[key]=value
            v133=dict(v14)
            del v133['src/turn_evidence.py']
            for rel in ('src/cycle.py','src/reconcile.py','src/turn_packet.py'):
                value=previous(rel,'1.3.3')
                if rel=='src/turn_packet.py' and level=='before':
                    value=value.replace(b'NOTE_LIMIT=4000',b'NOTE_LIMIT=1600').replace(b'RECEIPT_LIMIT=32768',b'RECEIPT_LIMIT=32000')
                v133[rel]=value
            for rel in ('src/turn_evidence.py','src/AGENTS.md'):
                dest[rel]=(D/rel).read_bytes()
            v14['src/AGENTS.md']=dest['src/AGENTS.md']
            dest['src/guest_recovery.py']=previous('src/guest_recovery.py','1.6')
            dest['src/controller.py']=i.recovery_controller(dest['src/controller.py'].decode()).encode()
            v13=dict(v133)
            # Dashboard releases through 1.3.2 shared the same controller and pilot.
            for rel in ('src/cycle.py','src/reconcile.py','src/forge_build.py'):
                v13[rel]=previous(rel,'1.3')
            for name in ('build_log.py','corrected.rs'):
                v13['src/cycle_pilot/'+name]=previous('pilot/'+name,'1.3')
            v13['src/cycle-files.json']=json.dumps({k[16:]:sha(v) for k,v in v13.items()
                if k.startswith('src/cycle_pilot/')},sort_keys=True,indent=2).encode()
            v131=dict(v13)
            page=i.dashboard(v13['assets/index.html'].decode())
            v131['assets/index.html']=page.encode()
            dest['assets/index.html']=i.once(page,'</title>', '</title>\n'+favicon).encode()
            v132=dict(v131)
            v132['assets/index.html']=dest['assets/index.html']
            dest['assets/index.html']=i.tab_status(v132['assets/index.html'].decode()).encode()
            v14['assets/index.html']=v133['assets/index.html']=dest['assets/index.html']
            dest['assets/index.html']=i.recovery_page(dest['assets/index.html'].decode()).encode()
            v15=dict(dest)
            for name in ('cycle','forge_build','turn_evidence','reconcile'):
                k='src/'+name+'.py'
                v15[k]=previous(k,'1.5')
            dest.update(pilot16)
            dest['src/receipt_types.py']=(D/'src/receipt_types.py').read_bytes()
            v16=dict(dest)
            for name in ('turns','cycle','guest_recovery','reconcile','fresh','quiet_boot'):
                k='src/'+name+'.py'
                dest[k]=(D/k).read_bytes()
            dest['src/runner.py']=i.retry_runner(dest['src/runner.py'].decode()).encode()
            dest['assets/index.html']=i.fresh_page(dest['assets/index.html'].decode()).encode()
            label=level+'-'+style
            def origin_tag(group,source):
                group['src/cycle-origin.json']=json.dumps({'rollback':source}).encode()
            def upgrade(route,prior,origin):
                origin_tag(v132,origin)
                past=manifest(prior)
                last=manifest(v132)
                frozen132[label+route]=dict(base=past,new=last,same=same)
                for suffix,source,restore in ((route,past,origin),('-cycle132'+route,last,'Cycle 1.3.2 from '+origin)):
                    origin_tag(v133,restore)
                    recent=manifest(v133)
                    frozen133[label+suffix]=dict(base=source,new=recent,same=same)
                    for path,prior_files,prior_name in ((suffix,source,restore),
                            ('-cycle133'+suffix,recent,'Cycle 1.3.3 from '+restore)):
                        origin_tag(v14,prior_name)
                        old14=manifest(v14)
                        frozen14[label+path]=dict(base=prior_files,new=old14,same=same)
                        for route,files,origin in ((path,prior_files,prior_name),
                                ('-cycle14'+path,old14,'Cycle 1.4 from '+prior_name)):
                            origin_tag(v15,origin)
                            old15=manifest(v15)
                            frozen15[label+route]=dict(base=files,new=old15,same=same)
                            for suffix,source,restore in ((route,files,origin),
                                    ('-cycle15'+route,old15,'Cycle 1.5 from '+origin)):
                                origin_tag(v16,restore)
                                old16=manifest(v16)
                                frozen16[label+suffix]=dict(base=source,new=old16,same=same)
                                origin_tag(dest,restore)
                                versions[label+suffix]=dict(base=source,new=manifest(dest),same=same)
                                origin_tag(dest,'Cycle 1.6 from '+restore)
                                versions[label+'-cycle16'+suffix]=dict(base=old16,new=manifest(dest),same=same)
            for suffix,original,origin in [('-cycle1',old,'Cycle 1'),('',base,'Turns')]:
                origin_tag(v11,origin)
                frozen[label+suffix]=dict(base=manifest(original),new=manifest(v11),same=same)
                newer='-cycle11-v1' if suffix else '-cycle11'
                for key,prior,rollback in [(newer,v11,'Cycle 1.1 from '+origin),(suffix,original,origin)]:
                    origin_tag(v12,rollback)
                    frozen12[label+key]=dict(base=manifest(prior),new=manifest(v12),same=same)
                    via12='-cycle12'+('-v11' if prior is v11 else '')+('-v1' if suffix else '')
                    for path,files,previous_name in [(via12,v12,'Cycle 1.2 from '+rollback),(key,prior,rollback)]:
                        origin_tag(v13,previous_name)
                        frozen13[label+path]=dict(base=manifest(files),new=manifest(v13),same=same)
                        for route,prior_files,origin_name in (
                            (path,files,previous_name),('-cycle13'+path,v13,'Cycle 1.3 from '+previous_name)):
                            origin_tag(v131,origin_name)
                            frozen131[label+route]=dict(base=manifest(prior_files),new=manifest(v131),same=same)
                            upgrade(route,prior_files,origin_name)
                            upgrade('-cycle131'+route,v131,'Cycle 1.3.1 from '+origin_name)
            # The public staging tree always represents a direct upgrade from Turns.
            origin_tag(dest,'Turns')
            if manifest(dest)!=versions[label]['new']:
                raise ValueError('Staging tree differs from installer '+label)
            for k,v in dest.items():
                p=D/'stage'/level/style/k
                p.parent.mkdir(exist_ok=True,parents=True)
                p.write_bytes(v)
    if sha(json.dumps(frozen,indent=2,sort_keys=True).encode())!='a7d4b7619fee251fd19efbf4d5a7e383885872219709e28fab3c0d4d8ff6d0c6':
        raise ValueError('Cycle 1.1 rollback inputs changed')
    if sha(json.dumps(frozen12,indent=2,sort_keys=True).encode())!='96c658a982fddccc1eb20b227db669c6723d27383e9e4584d725386e261a9515':
        raise ValueError('Cycle 1.2 rollback inputs changed')
    if sha(json.dumps(frozen13,indent=2,sort_keys=True).encode())!='0609ff816046fa74e98f2b478ca2804da9faa9cbcf8e465e9589e8065f8dcec6':
        raise ValueError('Cycle 1.3 rollback inputs changed')
    if sha(json.dumps(frozen131,indent=2,sort_keys=True).encode())!='aa155b78f401bdf69ba5845ec8afe4690815253824f3cd49e544a610b0c0d539':
        raise ValueError('Cycle 1.3.1 rollback inputs changed')
    if sha(json.dumps(frozen132,indent=2,sort_keys=True).encode())!='f62c8861224a26532ddf8a1f75f98b2037a3e4826e4efa304be18e5f1ff88e98':
        raise ValueError('Cycle 1.3.2 rollback inputs changed')
    if sha(json.dumps(frozen133,indent=2,sort_keys=True).encode())!='45c4d68a752b534b700504a7e19ca2629b17f932ba4593c7de8884cfa50e2bc8':
        raise ValueError('Cycle 1.3.3 rollback inputs changed')
    if sha(json.dumps(frozen14,indent=2,sort_keys=True).encode())!='b25789fd22f2e37201a03085bde7a39b5b15f9677a8bcf3e870f81ff5eabb753':
        raise ValueError('Cycle 1.4 rollback inputs changed')
    if sha(json.dumps(frozen15,indent=2,sort_keys=True).encode())!='9247de13e34c7031e19ff5729f843c1e9750a19fd6e0052b710fcecf08f74140':
        raise ValueError('Cycle 1.5 rollback inputs changed')
    if sha(json.dumps(frozen16,indent=2,sort_keys=True).encode())!='3b894d3b99eeca8f930934052bbb4cca7185e07dea8c3a786771b7341f3fcd20':
        raise ValueError('Cycle 1.6 rollback inputs changed')
    for f in legacy.rglob('*.txt'):
        data['source/'+f.relative_to(D).as_posix()]=f.read_bytes()
    data['manifest.json']=json.dumps(versions,indent=2,sort_keys=True).encode()
    data['__main__.py']=(D/'installer.py').read_bytes()
    for f in (D/'tests').glob('*'):
        if f.is_file():data['tests/'+f.name]=f.read_bytes()
    for k in ['README.md','upgrade.sh','pack.py','integrate.py','panel.html','panel.js','panel.css','drawer.css','drawer.js','drawer.html','tab.js','test-report.txt']:
        if (D/k).exists():data['source/'+k]=(D/k).read_bytes()
    for k,v in dest.items():data['source/'+k]=v
    data['LICENSE']=P('ForgeLab/LICENSE').read_bytes()
    with zipfile.ZipFile(candidate,'w') as z:
        for k,v in sorted(data.items()):
            n=zipfile.ZipInfo(k,(2026,12,19,0,0,0))
            n.external_attr=0o100600<<16
            z.writestr(n,v,compress_type=zipfile.ZIP_DEFLATED,compresslevel=8)

def build():
    if not __debug__:raise SystemExit('Run the packer with assertions enabled')
    sys.path.insert(0,str(D.parent))
    from verify import check_candidate
    target=D.parent/'Foundry-Cycle.zip'
    # Publish only a fully tested candidate. Keep an earlier good installer on failure.
    with tempfile.TemporaryDirectory(prefix='.cycle-',dir=target.parent) as staging:
        candidate=P(staging)/target.name
        assemble(candidate)
        check_candidate(candidate)
        candidate.replace(target)
    print('Verified',sha(target.read_bytes()),target.name)
    print('Promotion HOLD. No native kernel build or qualification was run.')
if __name__=='__main__':build()
