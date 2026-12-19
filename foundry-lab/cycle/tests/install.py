"""Temporary Linux account tree. Use the real staged controller. Substitute only the user service manager."""
import json, os, socket, signal, subprocess, sys, time, shutil, tempfile, zipfile, runpy, types
from pathlib import Path
z=Path('Foundry-Cycle.zip').resolve()
which=sys.argv[1]
with tempfile.TemporaryDirectory(prefix='foundry-install-') as tmp:
    h=Path(tmp)
    os.environ['HOME']=tmp
    os.environ['PATH']=tmp+'/bin:/usr/bin:/bin'
    p=h/'.local/share/foundry-lab'
    state=h/'.local/state/foundry-lab'
    root=state/'KernelFoundryTesting'
    shutil.copytree('ForgeLab/src',p/'src',ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copy('Foundry-Setup.py',p/'src/standby.py')
    shutil.copytree('ForgeLab/proof',p/'proof')
    shutil.copytree('ForgeLab/assets',p/'assets')
    shutil.copy('kf-turns/turns.py',p/'src/turns.py')
    shutil.copytree(Path('lab-maint',which,'src'),p/'src',dirs_exist_ok=True)
    tab=p/'assets/index.html'
    shutil.copy(Path('lab-maint',which,'assets/staged-turns.html'),tab)
    suffix=next((a[6:] for a in sys.argv if a.startswith('--from-cycle')), '')
    prior='1.6' if suffix.startswith('-cycle16') else '1.5' if suffix.startswith('-cycle15') else '1.4' if suffix.startswith('-cycle14') else '1.3.3' if suffix.startswith('-cycle133') else '1.3' if suffix.startswith('-cycle13') else '1.2' if suffix.startswith('-cycle12') else '1.1' if suffix.startswith('-cycle11') else ('1' if suffix else None)
    if prior:
        with zipfile.ZipFile(z) as arc:
            v=json.loads(arc.read('manifest.json'))[which+'-staged'+suffix]
            for name,dig in v['base'].items():
                dst=p/name
                dst.parent.mkdir(parents=True,exist_ok=True)
                dst.write_bytes(arc.read('files/'+dig))
    def installed():
        return {str(f.relative_to(p)):f.read_bytes() for d in ('src','assets') for f in (p/d).rglob('*')
                if f.is_file() and '__pycache__' not in f.parts}
    before=installed()
    oldpage=tab.read_bytes()
    oldctrl=(p/'src/controller.py').read_bytes()
    shutil.copytree('KernelFoundryTesting',root,ignore=shutil.ignore_patterns('__pycache__'))
    (root/'.kf738-install.json').write_text('{}')
    (state/'paused').write_text('Unreal detected')
    sys.path.insert(0,str(p/'src'))
    import journal
    jj=journal.Journal()
    jj.event('lab','Pause requested','Unreal detected')
    if '--queued' in sys.argv:
        slot=dict(arm='reference',layer='kvm',cores=2,rounds=2,mb=12,mib=768)
        build=json.loads((p/'proof/coverage.json').read_text())
        saved=dict(id='a'*12,head='b'*64,kind='qualification',mode='kvm',actor='owner',created='fixture',
                   target='corrected',state='blocked',detail='Pi EULER expected once, got 0',plan=[slot]*4,
                   done=[],attempts=[dict(step=1,tag='c'*24,status='failed',slot=slot)],
                   bundle=(p/'proof/runtime.sha256').read_text().strip())
        jj.event('lab','Blocked',saved['detail'],saved,tag='c'*24)
    fresh='--fresh' in sys.argv
    if fresh:
        assert '--open' in sys.argv and prior=='1.6'
        row=json.loads((root/'ledger.jsonl').read_bytes().splitlines()[-1])
        jj.event(row['actor'].lower(),'Note',f"KFT738 #{row['seq']} {row['hash']} | {row['case']} {row['state']} | HOLD\n{row['note']}")
    jj.db.close()
    orig=(root/'ledger.jsonl').read_bytes()
    (h/'bin').mkdir()
    for n in ['codex','claude']:
        shutil.copy('kf-turns/fixture_client.py',h/'bin'/n)
        (h/'bin'/n).chmod(0o700)
    driver=h/'bin/systemctl'
    driver.write_text('#!/bin/sh\necho inactive\n')
    opened='--open' in sys.argv
    if opened:
        assert prior in ('1.4','1.5','1.6') and '--queued' not in sys.argv
        # Stand-in for the local MCP service. No connections leave the test host.
        listener=socket.socket()
        listener.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        listener.bind(('127.0.0.1',3006))
        listener.listen(4)
        driver.write_text("""#!/bin/sh
case "$2" in
  start) touch "$HOME/fake-online" ;;
  stop) rm -f "$HOME/fake-online" ;;
  is-active) if test -f "$HOME/fake-online"; then echo active; else echo inactive; fi ;;
esac
""")
    driver.chmod(0o700)
    m=types.ModuleType('test_install')
    with zipfile.ZipFile(z) as arc:exec(compile(arc.read('__main__.py'),'__main__.py','exec'),m.__dict__)
    assert m.APP==p
    assert (root/'ledger.jsonl').is_file()
    proc=None
    fail=False
    def stop():
        global proc
        if proc is not None:
            proc.terminate()
            assert proc.wait(10)==0
            proc=None
    def ctl(action,name):
        global proc,fail
        if name==m.MCP:return
        assert name==m.UNIT
        if action=='stop':stop();return
        assert action=='start' and proc is None
        if fail:
            fail=False
            raise ValueError('injected start failure')
        proc=subprocess.Popen(['/usr/bin/python3','-E','-s','-B',str(p/'src/standby.py'),'serve'],cwd=h)
    m.ctl=ctl
    try:
        files=m.load(z)
        m.bring_up(False,prior)
        if opened:
            assert m.owner_action('resume')['mcp']
            m.setup(files,fresh)
            s=m.dashboard()
            assert s['phase']=='open' and s['mcp']
            assert not s['relay']['active'] and not s['queue'] and not (h/'calls').exists()
            if fresh:
                c=s['relay']['cycle']
                assert c['reset_after']==row['seq'] and c['next']=='native' and not c['current']
                assert not c['research_every_turn'] and not (root/'inbox/shared/AGENTS.md').exists()
                assert orig==(root/'ledger.jsonl').read_bytes()
                print('PASS clean start during update with existing preferences and ledger intact')
            else:
                assert s['relay']['cycle']['research_every_turn']
                assert (root/'inbox/shared/AGENTS.md').read_bytes()==(p/'src/AGENTS.md').read_bytes()
            print('PASS real HTTP pause, setup, restart and reopen. No model or guest launch.')
            m.owner_action('pause')
        elif '--queued' in sys.argv:
            m.setup(files)
            assert m.dashboard()['queue'][0]['state']=='blocked'
            assert m.dashboard()['relay']['cycle']['research_every_turn']
            assert journal.Journal().get(saved['id'])==saved
        else:assert m.change(files,True)
        assert m.dashboard()['pause_cause']==('owner' if opened else 'unreal') and not m.dashboard()['mcp']
        assert m.dashboard()['relay']['cycle']['release']=='1.7'
        assert b'id="drawerClose"' in tab.read_bytes()
        assert b'<link rel="icon"' in tab.read_bytes() and b'tabStatus(s)' in tab.read_bytes()
        if prior in ('1.3','1.3.3','1.4','1.5'):
            expected={'src/cycle.py','src/turn_packet.py','src/turn_evidence.py','src/AGENTS.md',
                      'src/reconcile.py','src/cycle-origin.json','src/guest_recovery.py','src/controller.py',
                      'src/forge_build.py','src/retry_guard.py','assets/index.html'}
            expected.update({'src/receipt_types.py','src/cycle-files.json','src/cycle_pilot/audit.py',
                             'src/cycle_pilot/recipe.sh','src/cycle_pilot/foundry_objcheck.rs'})
            if prior in ('1.4','1.5'):expected.remove('src/AGENTS.md')
            if prior=='1.5':expected-={'src/controller.py','src/turn_packet.py','src/retry_guard.py',
                                       'src/guest_recovery.py','assets/index.html'}
            if prior=='1.3':
                expected.update({'src/forge_build.py','src/cycle-files.json','src/cycle_pilot/build_log.py',
                                 'src/cycle_pilot/corrected.rs','assets/index.html'})
            expected.update({'src/runner.py','src/quiet_boot.py','src/turns.py','src/fresh.py','assets/index.html','src/guest_recovery.py'})
            assert {k for k,v in installed().items() if v!=before.get(k)}==expected
        if prior=='1.6':
            assert {k for k,v in installed().items() if v!=before.get(k)}=={
                'src/cycle.py','src/turns.py','src/reconcile.py','src/guest_recovery.py','src/fresh.py','src/runner.py','src/quiet_boot.py',
                'src/cycle-origin.json','assets/index.html'}
        assert not (h/'calls').exists()
        assert not m.change(files,True)
        version=subprocess.check_output(['/usr/bin/python3','-I',str(z),'--check'],text=True).splitlines()[0]
        assert 'Cycle 1.7' in version
        print(version)
        assert m.change(files,False)
        assert installed()==before
        assert oldpage==tab.read_bytes() and oldctrl==(p/'src/controller.py').read_bytes()
        print('PASS staged startup with live HTTP, installer, idempotence, ZIP check, uninstall and exact restoration')
        fail=True
        try:m.change(files,True)
        except RuntimeError as e:assert 'Previous release restored' in str(e)
        else:raise AssertionError
        assert installed()==before
        assert ('cycle' in m.dashboard()['relay'])==bool(prior) and oldpage==tab.read_bytes() and orig==(root/'ledger.jsonl').read_bytes()
        print('PASS injected service startup failure restored original dashboard without altering the ledger')
        tab.write_bytes(oldpage+b'\nmy customization')
        try:m.change(files,True)
        except ValueError as e:assert 'Unknown or customized' in str(e)
        else:raise AssertionError
        assert tab.read_bytes().endswith(b'my customization')
        print('PASS existing owner modification preserved')
    finally:
        stop()
        if opened:listener.close()
