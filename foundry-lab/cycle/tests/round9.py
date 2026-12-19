"""Reproduce lost start records. Synthetic serial tests never award boot credit."""
from pathlib import Path
import copy,json,threading
from unittest.mock import patch


def sample(tag):
    import host
    oracle=json.loads((host.BASE/'proof/oracle.json').read_text())
    pi=oracle['pi']
    return f"""KF LIMITS tag={tag} cpu=200000/100000 memory=134217728 affinity=2 layer=kvm arm=reference
FOUNDRY_TIMING calls=786432 digest={oracle['digest']} ns=42 width=2
FOUNDRY: int_pow=65536 int_sqrt=65536 num_digits=65536 upstream_vectors=30 PASS
KF6_BBP n=2 value={pi}
KF6_MACHIN n=3 value={pi}
KF6_MACHIN_DONE
KF BEGIN tag={tag} pid=1 release=7.3.8-kf-pair cpus=2 usable=776364032
KF6_EULER pid=32 value={pi}
KF6_EULER_DONE
KF CHILD /euler code=0 signal=0
KF ROUND tag={tag} round=1 of=2 workers=2 mib=24 atomic=65536
KF ROUND tag={tag} round=2 of=2 workers=2 mib=24 atomic=65536
KF TAINT value=0
KF SUMMARY tag={tag} status=0 errors=0 warnings=0
KF RESTART tag={tag}
reboot: Restarting system
"""


def run(lab,h,rejects):
    import cycle,host,runner,guest_recovery as gr,quiet_boot as quiet
    from journal import now
    assert h==Path.home() and h.name.startswith('cycle-offline-')
    tag='9'*24
    caps=dict(kvm=True,ram=31962,available=51000,hostram=63924,cpus=2,hostcpus=16,ids=[0,1])
    slots=cycle.job_plan(caps)
    arm=slots[0]
    text=sample(tag)
    begin=next(x for x in text.splitlines(True) if x.startswith('KF BEGIN '))
    assert runner.validate(text,arm,tag,caps)['width']==2
    missing=text.replace(begin,'')
    init='[    1.301234] Run /init as init process\n'
    record=dict(tag=tag,status='failed',reason=gr.NO_BOOT,step=1,slot=arm,exit=0,
                forced_stop=False,limits=caps)
    log=host.STORE/'logs'/(tag+'.log')

    def fixture(data,kind,retry,**overrides):
        log.write_bytes(data.replace('\n','\r\n').encode())
        a=dict(record,sha256=host.sha(log),**overrides)
        report,want=gr.serial_report(a)
        assert report['startup']==kind and want==retry,(report,kind,retry)
        assert host.sha(log)==a['sha256']
        if data!=text:
            try:runner.validate(data,arm,tag,caps)
            except (runner.Fault,ValueError):pass
            else:raise AssertionError('invalid recording accepted')
        return a

    fixture(text,'exact',False)
    fixture(missing,'absent',True)
    fixture(text.replace(begin,'prefix '+begin),'embedded',True)
    fixture(text.replace(begin,begin[:48]+init+begin[48:]),'split',True)
    fixture(text.replace(begin,begin*2),'duplicate',False)
    fixture(text.replace(begin,begin[:37]+'\n'),'malformed',False)
    fixture(text.replace(begin,begin[6:]),'fragment',False)
    for key in (tag,'pid=1','7.3.8-kf-pair','cpus=2'):
        fixture(text.replace(begin,begin.replace(key,key+'0')),'mismatch',False)
    fixture(text.replace('usable=776364032','usable=1'),'memory',False)
    for key in ('round=1','reboot: Restarting','status=0','value=314','KF CHILD','KF RESTART','KF LIMITS','KF TAINT'):
        fixture(missing.replace(key,'lost'),'absent',False)
    fixture(missing+'WARNING: test\n','absent',False)
    fixture(missing,'absent',False,forced_stop=True)
    fixture(missing,'absent',False,exit=1)
    fixture(missing,'absent',False,reason='Pi disagreement EULER')
    first=fixture(missing,'absent',True)
    assert gr.serial_report(first)[0]['observation'].endswith('Euler completed and exited successfully')
    print('PASS original validator rejects every invalid recording. Only isolated absent, joined or split start triggers a fresh boot.')

    q=dict(kind='qualification',id='e'*12,actor='owner',head='7'*64,state='blocked',
           detail=gr.NO_BOOT,plan=slots,done=[],attempts=[first],bundle=lab.bundle,
           qualification=dict(tag='',config=lab.coverage['config'],images=lab.coverage['images'],
                              helpers=lab.relay.original,automatic=False,build=lab.bundle))
    cycle.image_mount(q,arm,first)
    lab.book.event('lab','Blocked',q['detail'],q,tag=tag,log=first['sha256'])
    lab.heartbeat=now()
    before=copy.deepcopy(q)
    # recovery.py leaves a selected native build. Use an independent baseline
    # selection directory so the real build identity check still runs here.
    series=h/'baseline-series'
    series.mkdir()
    with patch.object(gr,'unreal',return_value=[]),patch.object(cycle,'CURRENT',series/'current.json'):
        assert cycle.selection(lab)==q['qualification']['build']
        gr.recover(lab,q)
        assert q['state']=='queued' and q['replay_of']==tag and not q['done']
        assert q['attempts']==before['attempts'] and not cycle.last_qualification()['tests']
        assert quiet.prepare(q,dict(first,step=2)) is None
        rejects(lambda:quiet.prepare(q,dict(first,kernel='changed')))
        rejects(lambda:quiet.build(b'bad cpio',h))
        # Observe the actual argument vector before Podman launch. This is a fixture.
        probe=h/'retry-probe.cpio'
        ident='a'*64
        cmd=[]
        def inspect(args,**kw):
            cmd.extend(args)
            raise runner.Interrupted()
        with patch.object(quiet,'prepare',return_value=probe),patch.object(runner,'image',return_value=ident),\
             patch.object(runner,'admission'),patch.object(runner,'resources',return_value=caps),\
             patch.object(runner.subprocess,'Popen',side_effect=inspect):
            try:runner.execute(arm,'d'*24,threading.Event(),lambda *_:None,dict(first),q)
            except runner.Interrupted:pass
            else:raise AssertionError('unexpected process launch')
        assert cmd[cmd.index(ident)-2:cmd.index(ident)]==['-v',str(probe)+':/lab/probe.cpio:ro,nodev,nosuid,noexec']
        assert '--network=none' in cmd and '--read-only' in cmd and '--device=/dev/kvm' in cmd
        tag2='8'*24
        log2=host.STORE/'logs'/(tag2+'.log')
        log2.write_bytes(missing.replace(tag,tag2).encode())
        q=lab.book.get(q['id'])
        q.update(state='blocked',detail=gr.NO_BOOT)
        q['attempts'].append(dict(first,tag=tag2,sha256=host.sha(log2)))
        lab.book.event('lab','Blocked',q['detail'],q,tag=tag2,log=host.sha(log2))
        gr.recover(lab,q)
        assert q['state']=='failed' and not q['done'] and not lab.book.jobs(True)
        assert host.sha(log)==first['sha256'] and host.sha(log2)==q['attempts'][-1]['sha256']
        assert lab.book.verify()
    print('PASS one fresh attempt across restart, immutable logs, isolated read-only probe, same slot, no failed-boot credit')
