"""Cycle 1.6. Check typing, agreement and the durability of every object receipt."""
from pathlib import Path
import json
from round6 import build_fixture

def run(home):
    import forge_build as kit
    assert Path.home()==home and home.name.startswith('cycle-offline-')
    target=home/'round8'
    target.mkdir()
    old=build_fixture(target,5)
    out=target/'out'
    base=out/'2/corrected'
    pre=out/'1/check-candidate'
    # Exercise actual controller archive limits before checking individual files.
    import tarfile
    archive=target/'saved.tar'
    with tarfile.open(archive,'w') as f:f.add(out,arcname='.')
    kit.unpack(archive,target/'copy')
    assert kit.verify_build(target/'copy',5)['objcheck']==old['objcheck']
    def reject(path,field,edit):
        raw=path.read_bytes()
        doc=json.loads(raw)
        edit(doc)
        path.write_text(json.dumps(doc))
        try:
            kit.verify_build(out,5)
        except ValueError as exc:
            assert path.name in str(exc) and field in str(exc),exc
        else:raise AssertionError(field)
        finally:path.write_bytes(raw)
    for path,keys in ((base/'foundry_math.o.kbuild.json',['argv','files','object_sha256','rust_flags']),
                      (pre/'objects.json',['objects','flags','arm']),
                      (base/'linked.json',['rust','vmlinux','archives']),
                      (out/'manifest.json',['stage','promotion','trials','arms']),
                      (base/'foundry_math.o.objcheck.json',['exports','functions','undefined','object_sha256']),
                      (base/'foundry_math.o.audit.json',['object_sha256']),
                      (out/'objcheck-compiler.json',['compile_ms','source_sha256'])):
        for key in keys:
            reject(path,key,lambda x:x.pop(key))
            reject(path,key,lambda x:x.update({key:True}))
        reject(path,'extra',lambda x:x.update(extra=0))
    reject(pre/'objects.json','objects[0].size',lambda x:x['objects'][0].update(size=True))
    reject(base/'linked.json','rust[0].address',lambda x:x['rust'][0].pop('address'))
    reject(out/'manifest.json','arms.reference.rust[0].relocations',
           lambda x:x['arms']['reference']['rust'][0]['relocations'][0].__setitem__(0,False))
    reject(base/'foundry_math.o.objcheck.json','functions[0].original_sha256',
           lambda x:x['functions'][0].update(original_sha256='e'*64))
    reject(pre/'foundry_bbp.o.objcheck.json','exports',lambda x:x.update(exports=['wrong']))
    reject(base/'foundry_math.o.audit.json','undefined',lambda x:x.update(undefined=[]))
    files=list(out.glob('*/*/*.o.objcheck.json'))
    assert len(files)==28
    for f in files:
        raw=f.read_bytes()
        try:
            f.unlink()
            try:kit.verify_build(out,5)
            except RuntimeError as exc:assert f.name in str(exc)
            except ValueError as exc:assert f.name in str(exc)
            else:raise AssertionError(f)
        finally:f.write_bytes(raw)
    f=files[0]
    raw=f.read_bytes()
    f.write_bytes(raw+b' ')
    assert kit.verify_build(out,5)['objcheck']!=old['objcheck']
    f.write_bytes(raw)
    assert kit.verify_build(out,5)['objcheck']==old['objcheck']
    print('PASS 28 mandatory object pairs, archive limits, digest replay, exact receipt fields and types, nested and cross-reader differences')

def release(home, installer):
    import forge_build as kit, cycle, sys, subprocess, base64
    from unittest.mock import patch
    with patch.dict(sys.modules,installer=installer):
        import stage5 as check
    test = home/'independent'
    test.mkdir()
    with check.release_lock(test):
        try:
            with check.release_lock(test):raise AssertionError('duplicate release test')
        except ValueError as e:assert 'running' in str(e)
    with check.release_lock(test):pass
    caps=dict(ram=24000,available=30000,hostram=48000,cpus=4,ids=[0,1,2,3])
    source=test/'linux.tar.xz'
    source.touch()
    bindgen=home/'.cargo/bin/bindgen'
    bindgen.parent.mkdir(parents=True,exist_ok=True)
    bindgen.touch()
    args=check.test_command(test,caps,'a'*24,source,Path('/usr'))
    assert {'--network=none','--cap-drop=ALL','--read-only','--security-opt=no-new-privileges'}<=set(args)
    assert all('/dev/kvm' not in s and 'KernelFoundryTesting' not in s for s in args)
    assert args[args.index('--rootfs')+2:][:3]==['/bin/bash','/checks/run.sh','/usr/bin/python3']
    assert args[-3:]==['5','4','18000']
    for script in [test/'empty-root/checks/run.sh',check.HERE/'kbuild.sh',check.CYCLE/'upgrade.sh']:
        subprocess.run(['bash','-n',script],check=True)
    assert (test/'empty-root/checks/power.sh').read_bytes()==(check.HERE/'power.sh').read_bytes()
    guard=test/'paused'
    state=dict(phase='open',coverage={'promotion':'HOLD'})
    with patch.object(installer,'GUARD',guard),patch.object(installer,'read_status',return_value=state),patch.object(kit,'unreal',return_value=[]) as ue:
        watch=check.Check()
        watch.guard(None)
        for why in ('pause','Unreal','phase','promotion'):
            guard.touch()
            if why!='pause':guard.unlink()
            ue.return_value=['UnrealEditor'] if why=='Unreal' else []
            state['phase']='paused' if why=='phase' else 'open'
            state['coverage']['promotion']='changed' if why=='promotion' else 'HOLD'
            try:
                if why=='pause':watch.guard(None)
                else:check.Check().guard(None)
            except ValueError:pass
            else:raise AssertionError(why)
    msg={'audit':{'refusal':'example'},'objcheck':{'functions':[]}}
    (test/'build.log').write_bytes(b'KF_OBJECT_PAIR '+base64.b64encode(json.dumps(msg).encode())+b'\n')
    report={}
    check.collect(test,report)
    assert report['disagreement']==msg
    root=home/'.local/state/foundry-checks'
    root.mkdir()
    label='stage5-10000000000.json'
    item=root/label
    index=root/'latest.json'
    info={'stage':5,'status':'PASS','pilot':kit.version(),'qualification_credit':False,
          'promotion':'HOLD','details':'private diagnostics'}
    assert not cycle.release_test()
    for edit in ({},{'status':'complete'},{'pilot':'other'},{'qualification_credit':True},{'stage':4}):
        item.write_text(json.dumps(dict(info,**edit)))
        index.write_text(json.dumps({'name':label,'sha256':kit.sha(item)}))
        row=cycle.release_test()
        if edit:assert not row
        else:assert row['context_only'] and not row['qualification_credit'] and 'details' not in row
    item.write_text(json.dumps(info))
    assert not cycle.release_test()
    index.write_text('not a report')
    assert not cycle.release_test()
    print('PASS private release lock, networkless stage 5 command, pause, Unreal, disagreement retention and status isolation')
