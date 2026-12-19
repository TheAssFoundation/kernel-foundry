"""Cycle 1.3 regression checks. All files here belong to the disposable offline fixture."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
from unittest.mock import patch
import gzip
import json
import subprocess
import sys


def run(installer, root, rejects):
    import cycle
    import edit_rules
    import forge_build
    from cycle_pilot.build_log import capture, diagnose

    warnings = 'warning: unreachable `pub` item\n'*3 + 'warning: 3 warnings emitted\n'
    error = 'ValueError: unsupported instruction foundry_math'
    old = 'Trial 1 • Kbuild candidate\n' + warnings + 'Traceback (most recent call last):\n' + error + '\n'
    assert diagnose(1, old).startswith('Builder exit 1 · '+error)
    assert diagnose(0, warnings).startswith('Build refused despite exit 0 · warning: unreachable')
    assert diagnose(0, 'Trial 1 • Kbuild candidate\n') is None
    assert diagnose(1, '').endswith('No output')
    assert 'HOLD · gate' in diagnose(2, 'HOLD · gate\nmake: *** Error 2')
    for text in ['warning: x', 'warn[dead_code]', 'error[E0080]', 'objtool: bad',
                 'HOLD · Rust audit · mismatch', 'orphan section', 'No such file']:
        assert diagnose(0, text)
    assert 'maintainer' in cycle.build_hint('build','native')
    assert 'maintainer' not in cycle.build_hint('unavailable','native')
    print('PASS final audit exception, diagnostic-only holds and separate capacity guidance')

    raw = b'[2026-12-19T00:00:00Z WARN  bindgen::ir] same\n'
    output = BytesIO()
    path = root/'kbuild.log.gz'
    source = raw*4096+b'real command\n'+raw
    capture(path, BytesIO(source), output)
    assert output.getvalue().count(raw)==1 and b'real command\n' in output.getvalue()
    assert gzip.decompress(path.read_bytes())==source
    rejects(lambda:capture(root/'fail.gz',BytesIO(raw*50+warnings.encode()),BytesIO()))
    assert gzip.decompress((root/'fail.gz').read_bytes())==raw*50+warnings.encode()
    print('PASS compressed prelink log restores every byte and leaves warnings fatal')

    rejects(lambda:edit_rules.check('x.isqrt()', 'int_sqrt'))
    assert cycle.editable_helpers({})==[]
    for stage in (3,4,5):
        assert cycle.editable_helpers(dict(stage=stage))==forge_build.HELPERS[:stage]
    with patch.object(cycle,'read_current',lambda:None):
        packet={'previous_handoff':'Does the pilot build?', 'files':{}}
        cycle.annotate(packet,[{'seq':1,'note':'fixture'}],{})
        assert packet['cycle']['editable_helpers']==[] and packet['cycle']['release']==cycle.RELEASE
        assert 'cycle/recipe.sh' in [p['file'] for p in packet['files'].values()]
        # Supplying a bogus permission in the prompt cannot authorize an edit.
        packet['cycle']['editable_helpers']=['int_sqrt']
        edit=dict(action='edit',helper='int_sqrt',body='x',state='REPORTED')
        rejects(lambda:cycle.check_proposal(edit,packet,[],[dict(file='cycle/corrected.rs')]))
    print('PASS native packet, eligible helper list, selected-build gate and isqrt exclusion')

    # No access to a real home or live service. Bind a mock receipt to a private log.
    kft=root/'history'
    (kft/'vault').mkdir(parents=True)
    prev='a'*64
    tag='claude-'+prev[:10]+'-'+'d'*10
    log=kft/'runs'/tag/'build.log'
    log.parent.mkdir(parents=True)
    log.write_bytes(old.encode())
    receipt=dict(format='foundry-cycle-1',actor='claude',input_ledger=prev,run=dict(id=tag),
                 cycle=dict(action='native',run=tag,log=sha256(log.read_bytes()).hexdigest()))
    data=json.dumps(receipt).encode()
    h=sha256(data).hexdigest()
    (kft/'vault'/h).write_bytes(data)
    row=dict(seq=2,actor='Claude',state='BLOCKED',prev=prev,
             artifacts=[dict(path='vault/'+h,source='inbox/shared/claude/'+h+'/receipt.txt',sha256=h)])
    ledger=kft/'ledger.jsonl'
    ledger.write_text(json.dumps(row)+'\n')
    initial=ledger.read_bytes()
    with patch.object(installer,'KFT',kft),patch.object(installer,'TURNS',kft):
        output=StringIO()
        with redirect_stdout(output):installer.previous_native_stop()
        assert 'foundry_math instruction' in output.getvalue()
        log.write_text('private changed content')
        output=StringIO()
        with redirect_stdout(output):installer.previous_native_stop()
        assert 'unverified' in output.getvalue() and 'private' not in output.getvalue()
    assert initial==ledger.read_bytes()
    print('PASS prior native log confirmation, digest mismatch withheld and ledger preserved')

    for name,args in [('finish.py',['3']), ('audit.py',[str(root),str(root),'invalid','3'])]:
        rc=subprocess.run([sys.executable,'-I','-B',forge_build.PILOT/name,*args],
                          cwd=root,capture_output=True,text=True)
        assert rc.returncode!=0 and rc.stderr.startswith('HOLD · ') and len(rc.stderr.splitlines())==1
    print('PASS single-line audit and comparison failures')
