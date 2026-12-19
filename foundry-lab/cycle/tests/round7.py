"""Offline 1.5 regressions. No live account, container, KVM or promotion."""
import contextlib, io, json, os, subprocess, sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def run(lab, home, rejects, installer):
    import cycle, guest_recovery as gr, forge_build as kit, retry_guard, turn_packet as tp
    import turn_evidence as te, host, runner
    from journal import now
    from round6 import build_fixture
    assert home==Path.home() and home.name.startswith('cycle-offline-')
    root=home/'round7'
    root.mkdir()
    packet=dict(ledger='b'*64,agents=tp.standing_rules(root)[0],
                cycle=dict(next='native',build={},pilot_sha256=kit.version()))
    relay=SimpleNamespace(guard=lambda *_:None,save=lambda **kw:None)
    proposal=dict(case='BUILDER',action='native',state='REPORTED',helper='',body='',question='What changed?')
    def apply(name,fn):
        folder=root/name
        folder.mkdir()
        payload=dict(text='fixture only',receipt='{}')
        with patch.object(kit,'execute',fn),patch.object(cycle,'read_current',return_value=None):
            audit=cycle.implement(relay,folder,proposal,packet,[],[dict(file='cycle/foundry/candidate.rs')],payload)
        assert audit==json.loads(payload['receipt'])['cycle']
        return audit,payload

    def versioned(relay,folder,stage,head):
        result=build_fixture(folder,stage)
        (folder/'out/gcc.txt').write_text('gcc (A/B) 16.2.1 2026/11/14\n')
        return result
    audit,payload=apply('slash',versioned)
    assert audit['status']=='linked' and audit['compiler_versions']['gcc']=='gcc 16.2.1'
    assert 'gcc 16.2.1' in payload['text']
    with patch.object(te,'summary',side_effect=ValueError('invalid receipt')):
        error,payload=apply('summary',versioned)
    assert error['failure_kind']=='receipt' and error['verified_manifest']==audit['result']['manifest']
    assert 'Post-link receipt held' in payload['text'] and 'Build held' not in payload['text']
    assert retry_guard.transient(error) and not retry_guard.transient(dict(error,failure_kind='build'))
    assert error['result'] is None and payload['state']=='BLOCKED'
    assert te.display_version('gcc',b'gcc (test) 14.0 /home/example')=='gcc 14.0'
    # Execute only the fixed prelude, replacing compiler processes and the final exec.
    version={'gcc':b'gcc (Test/Vendor) 16.2.1\n','rustc':b'rustc 1.100.1 (test)\n','bindgen':b'bindgen 0.73.2\n'}
    out,err=io.StringIO(),io.StringIO()
    with (patch.object(sys,'argv',['-c','3','8','16384']),patch.object(os,'execv') as launch,
          patch.object(subprocess,'check_output',side_effect=lambda argv,**opts:version[argv[0]]),
          contextlib.redirect_stdout(out),contextlib.redirect_stderr(err)):
        exec(kit.VERSION_PROBE,{})
    launch.assert_called_once_with('/bin/bash',['/bin/bash','/pilot/native.sh','3','8','16384'])
    assert not out.getvalue()
    def failed(relay,folder,stage,head):
        (folder/'build.log').write_text(err.getvalue()+'Trial 1 • Kbuild candidate\nValueError: unsupported instruction foundry_math\n')
        raise ValueError('unsupported instruction foundry_math')
    failure,payload=apply('trial',failed)
    assert failure['version_source']=='container before build' and failure['failure_kind']=='build'
    for key,raw in version.items():
        assert failure['version_file_sha256'][key+'.txt']==tp.digest(raw)
        assert failure['compiler_versions'][key] in payload['text']
    forged=root/'forged'
    forged.write_text('Trial 1\n'+err.getvalue())
    rejects(lambda:te.probe_versions(forged))
    print('PASS version slash, separate post-link receipt hold and actual fixed compiler prelude with synthetic failed trial')

    # Actual upgrade and readback routines inside the temporary home.
    assert installer.STORE==host.STORE
    rules=installer.KFT/tp.AGENTS
    rules.parent.mkdir(parents=True,exist_ok=True)
    rules.write_bytes(b'Keep local observations.\r\n')
    rules.chmod(0o664)
    old=rules.read_bytes()
    installer.setup_rules()
    installer.setup_research()
    merged=rules.read_bytes()
    installer.setup_rules()
    installer.setup_research()
    assert rules.read_bytes()==merged and merged.endswith(old) and rules.stat().st_mode & 0o777==0o600
    for line in (kit.BASE/'src/AGENTS.md').read_bytes().splitlines():
        if line.startswith(b'- '):assert merged.count(line)==1
    assert (installer.STORE/'cycle'/('previous-rules-'+tp.digest(old)+'.md')).read_bytes()==old
    research=installer.KFT/tp.BRIEF
    research.write_text('Only a research brief')
    assert tp.standing_rules(installer.KFT)[0]['sha256']==host.sha(rules)
    for actor in ('codex','claude','codex','claude'):
        obj={}
        assert 'every turn' in tp.add_brief(obj,installer.KFT,[],actor)
        assert obj['research_brief']['sha256']==host.sha(research)
    rules.unlink()
    rules.symlink_to(research)
    rejects(installer.setup_rules)
    assert research.read_text()=='Only a research brief'
    rules.unlink()
    installer.setup_rules()
    assert rules.read_bytes()==(kit.BASE/'src/AGENTS.md').read_bytes()
    assert installer.settled_queue(dict(queue=[dict(state='blocked')]))
    for state in ('running','queued'):
        assert not installer.settled_queue(dict(queue=[dict(state=state)]))
    print('PASS owner setup, rules merge, backup, duplicate install, private mode, research every turn and symlink refusal')

    caps=dict(kvm=True,ram=31962,available=51000,hostram=63924,cpus=8,hostcpus=16,ids=list(range(8)))
    slots=cycle.job_plan(caps)
    spec=dict(tag='',build=lab.bundle,images=lab.coverage['images'],config=lab.coverage['config'],
              helpers=lab.relay.original,automatic=False)
    def stopped(job,tag,extra='',reason=gr.MISSING):
        slot=slots[0]
        record=dict(tag=tag,status='failed',reason=reason,step=1,slot=slot,exit=0)
        cycle.image_mount(job,slot,record)
        log=host.STORE/'logs'/(tag+'.log')
        log.write_text('KF BEGIN tag='+tag+' pid=1 release=7.3.8-kf-pair cpus='+str(slot['cores'])+' usable=16777216000\n'+
                       'KF CHILD /euler code=0 signal=0\n'+extra)
        record['sha256']=host.sha(log)
        job['attempts'].append(record)
        job.update(state='blocked',detail=reason)
        lab.book.event('lab','Blocked',reason,job,tag=tag,log=record['sha256'])
        cycle.snapshot(lab,job)
        return log
    def new(key):
        return dict(id=key*12,head='b'*64,actor='owner',kind='qualification',qualification=spec,
                    mode='kvm',target='corrected',bundle=lab.bundle,created='now',plan=slots,done=[],attempts=[])
    job=new('c')
    log=stopped(job,'a'*24)
    before=log.read_bytes()
    with patch.object(gr,'unreal',return_value=[]),patch.object(cycle,'read_current',return_value=None):
        lab.heartbeat=now()
        host.atomic(host.GUARD,'Paused by owner')
        gr.recover(lab,job)
        assert job['state']=='blocked'
        host.GUARD.unlink()
        with patch.object(gr,'unreal',return_value=['UnrealEditor']):gr.recover(lab,job)
        assert job['state']=='blocked'
        log.write_bytes(before+b'altered')
        rejects(lambda:gr.recover(lab,job))
        log.write_bytes(before)
        gr.recover(lab,job)
        assert job['state']=='queued' and not job['done'] and job['failed_serial']['hits']['child']==1
        assert cycle.last_qualification()['tests']==0
        # Read back the persisted job as after a restart. The second failure is terminal.
        job=lab.book.get(job['id'])
        stopped(job,'b'*24)
        gr.recover(lab,job)
        assert not lab.book.jobs(True) and job['state']=='failed' and len(job['attempts'])==2
        assert cycle.last_qualification()['diagnosis']['hits']['value']==0
        assert cycle.public(lab.relay)['booted']==[] and lab.book.verify()
        assert log.read_bytes()==before and lab.book.evidence(job['id'],1)['log']==before.decode()
        for i,(fault,text) in enumerate([('Pi disagreement EULER',''),(gr.MISSING,'WARNING: fixture\n'),
                (gr.MISSING,'KF6_EULER pid=2 value=12\n'),(gr.MISSING,'KF6_EULER pid=2 value=bad\n'),
                ('Restart not witnessed','')]):
            job=new(str(i))
            stopped(job,str(i)*24,text,fault)
            gr.recover(lab,job)
            assert job['state']=='failed' and not lab.book.jobs(True) and not job['done']
    print('PASS blocked queue recovery, pause and Unreal, tampered log, one replay across restart, terminal failures and zero boot credit')
