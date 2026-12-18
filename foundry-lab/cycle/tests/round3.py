"""Repeatable controller checks on the offline fixture. No client, service or kernel."""
from pathlib import Path
from unittest.mock import patch
import shutil
import contextlib
import runpy


def run(lab, tmp, rejects):
    import host, turns, turn_packet as tp, retry_guard as rg, cycle, forge_build as kit, edit_rules
    assert Path.home() == tmp and tmp.name.startswith('cycle-offline-') and host.STORE.is_relative_to(tmp)
    root = tmp/'round3'
    (root/'vault').mkdir(parents=True)
    brief = root/tp.BRIEF
    brief.parent.mkdir(parents=True)
    (brief.parent/'unrelated.md').write_text('Do not include.')
    assert tp.read_brief(root) is None
    for bad in [b'', b'  \n', b'\x00', b'a'*65537, b'\xff', b'password = example-value']:
        brief.write_bytes(bad)
        obj = {}
        assert 'Skipped' in tp.add_brief(obj,root,[],'codex') and not obj
    brief.unlink()
    brief.symlink_to(brief.parent/'unrelated.md')
    assert 'Skipped' in tp.add_brief({},root,[],'codex')
    brief.unlink()
    brief.symlink_to(brief)
    assert 'Skipped' in tp.add_brief({},root,[],'codex')
    brief.unlink()
    brief.write_text('π'*32768)
    brief.chmod(0o600)
    obj = {}
    tp.add_brief(obj,root,[],'codex')
    received = obj['research_brief']
    assert received['context_only'] and received['text'] == brief.read_text()
    assert received['sha256'] == host.sha(brief)
    row = dict(actor='Codex',seq=2,prev='a'*64,hash='b'*64,state='BLOCKED',type='work')
    tag = 'codex-'+'a'*10+'-'+'c'*10
    folder = cycle.directory(tag)
    folder.mkdir(parents=True)
    log = folder/'build.log'
    log.write_text('Trial 1 • Kbuild reference\n'+'z'*4500+'\nfoundry_bbp.o expected exports kf_bbp')
    audit = dict(brief_sha256=received['sha256'],status='blocked',action='native',stage=3,helper='',
                 environment='env',inputs=kit.version(),previous='',summary='Build held · fixture',log=host.sha(log))
    def vault():
        raw = tp.pack(dict(actor='codex',input_ledger=row['prev'],format=cycle.FORMAT,
                           run=dict(id=tag),cycle=audit)).encode()
        h = tp.digest(raw)
        (root/'vault'/h).write_bytes(raw)
        row['artifacts'] = [dict(sha256=h,path='vault/'+h,source='inbox/shared/codex/'+h+'/receipt.txt')]
    vault()
    assert 'already' in tp.add_brief({},root,[row],'codex')
    assert 'already' not in tp.add_brief({},root,[row],'claude')
    brief.write_text('A changed brief')
    assert 'already' not in tp.add_brief({},root,[row],'codex')
    print('PASS bounded opt-in brief, actor and digest binding, size, private data and redirected file checks')
    with patch.object(cycle,'STORE',tmp),patch.object(tp,'ledger_receipt',lambda *a:dict(run=dict(id=tag))):
        packet = dict(cycle={})
        cycle.incident(packet,row,audit)
        info = packet['cycle']['failure']
        assert info['context_only'] and len(info['tail']) == 4000 and 'kf_bbp' in info['tail']
        assert info['trial'].endswith('reference')
        log.write_text('changed')
        cycle.incident(packet,row,audit)
        assert 'tail' not in packet['cycle']['failure']
        log.write_text('password=example-value')
        cycle.incident(packet,row,dict(audit,log=host.sha(log)))
        assert 'tail' not in packet['cycle']['failure']
    print('PASS digest-bound incident, trial marker, bounded tail, private and changed log withheld')
    for text in ('let y = x as f64; y as u64', '0.5f32 as u64', '1e4 as u64', '2_f64 as u64'):
        rejects(lambda: edit_rules.check(text,'int_sqrt'))
    gate = runpy.run_path(str(kit.PILOT/'foundry_gate.py'))
    with contextlib.chdir(root):
        cfg = Path('.config')
        initial = 'CONFIG_RUST=y\nCONFIG_X86_64=y\nCONFIG_RUSTC_VERSION=110000\n'
        cfg.write_text(initial)
        rejects(gate['config'])
        cfg.write_text(initial+'CONFIG_RUST_OVERFLOW_CHECKS=y\n')
        assert gate['config']()[1] == 110000
        for flags in ['-Copt-level=s','-Coverflow-checks=n','-Coverflow-checks=y -Coverflow-checks=y',
                      '-Coverflow-checks=y -Coverflow_checks=n']:
            try:
                gate['snapshot'](Path('foundry_bbp.o'),Path('foundry_bbp.rs'),flags,flags,'rustc')
            except ValueError as exc:
                assert 'exactly one -Coverflow-checks=y' in str(exc),exc
            else:
                raise AssertionError('invalid overflow checks accepted')
    print('PASS missing overflow config and absent, disabled, duplicate or conflicting flags refused')
    cap = dict(hostram=63924,ram=31962,available=20000,cpus=8)
    rejects(lambda:kit.budget(cap))
    assert kit.budget(dict(cap,available=48000)) == (24576,8)
    with patch.object(kit,'readiness',lambda:[]),patch.object(kit,'resources',lambda:dict(cap,available=48000)),\
            patch.object(kit,'admission',lambda *a:None),patch.object(shutil,'disk_usage') as usage:
        usage.return_value.free=3*1024**3-1
        rejects(kit.preflight)
        usage.return_value.free+=1
        assert kit.preflight()['available']==48000
    with patch.object(rg,'environment',lambda:'env'),patch.object(rg,'latest_failure',lambda *a,**k:(2,audit)):
        rejects(lambda: cycle.preflight_retry([row]))
        cycle.preflight_retry([row],(2,rg.fingerprint(audit)))
        rejects(lambda: cycle.preflight_retry([row],(7,rg.fingerprint(audit))))
        for action,stage in [('crc16',4),('crc7_be',5)]:
            audit.update(action=action,stage=stage,previous='chosen')
            with patch.object(cycle,'read_current',lambda:dict(id='chosen',edits={},result=dict(stage=stage-1))):
                rejects(lambda:cycle.preflight_retry([row]))
                cycle.preflight_retry([row],(2,rg.fingerprint(audit)))
    assert all(rg.transient(dict(summary='Build held · '+msg)) for msg in rg.EARLY)
    assert not rg.transient(dict(summary='Build held · need compiler fix'))
    assert not rg.transient(dict(summary='Build held · Waiting for desktop memory headroom',log='a'*64))
    print('PASS edit floats, preflight memory and disk, native and both CRC stops before model use')
