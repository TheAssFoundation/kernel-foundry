"""Regression cases for Cycle 1.3.3, run in the offline test account."""
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import threading
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch


def image_failures(root):
    # Keep fixtures for systems without a host toolchain. Exercise real nested
    # make failures too when the local compiler and linker are available.
    trailer = "make[1]: *** [Kbuild:2: image] Error 1\nmake: *** [Makefile:2: bzImage] Error 2\n"
    yield "compile", "sample.c:1:23: error: bad_name\n" + trailer, "bad_name"
    yield "link", ("ld: sample.o: in function 'main':\nsample.c:(.text+0x5): undefined reference to missing_symbol\n"
                   "collect2: error: ld returned 1 exit status\n" + trailer), "missing_symbol"
    if not all(shutil.which(tool) for tool in ('make', 'gcc', 'ld')):
        return
    folder = root/'compiler'
    folder.mkdir()
    (folder/'Makefile').write_text('bzImage:\n\t@$(MAKE) -s -f Kbuild image\n')
    (folder/'Kbuild').write_text('image:\n\tgcc -o image sample.c\n')
    for name, source, detail in [
        ('gcc', 'int main(void) { return bad_name; }', 'bad_name'),
        ('ld', 'extern int missing_symbol(void); int main(void) { return missing_symbol(); }', 'missing_symbol')
    ]:
        (folder/'sample.c').write_text(source+'\n')
        proc = subprocess.run(['make', '-s', 'bzImage'], env={'PATH': os.environ['PATH'], 'LC_ALL': 'C'},
                              cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=30)
        assert proc.returncode and detail in proc.stdout and 'Error 2' in proc.stdout
        yield name, proc.stdout, detail


def receipt(root, name, text, detail):
    """Inject only the stopped process. Exercise real output checks, receipt and note."""
    import cycle
    import forge_build as kit
    folder = root/('image-'+name)
    folder.mkdir()
    raw = ('Trial 1 • Kbuild reference\n'+text).encode()
    relay = SimpleNamespace(guard=lambda head: None, save=lambda **fields: None, lock=threading.Lock(),
                            lab=SimpleNamespace(pending=set()))
    (kit.STORE/'logs').mkdir(exist_ok=True)

    def stopped(*args, stderr, **kwargs):
        stderr.write(raw)
        if name == 'burst':
            stderr.truncate(32*1024**2)
        stderr.flush()
        return SimpleNamespace(returncode=2, poll=lambda: 2)

    proposal = dict(action='native', helper='', body='', state='REPORTED', case='BUILDER', question='Does this build?')
    from turn_packet import standing_rules
    packet = dict(ledger='0'*64, agents=standing_rules(root)[0], cycle=dict(next='native', build={},pilot_sha256=kit.version()))
    payload = dict(text='Test evidence', receipt='{}')
    with (patch.object(kit, 'preflight', return_value={}), patch.object(kit, 'unreal', return_value=False),
          patch.object(kit, 'command', return_value=['fixture']), patch.object(kit.runner, 'halt'),
          patch.object(kit.subprocess, 'Popen', stopped)):
        result = cycle.implement(relay, folder, proposal, packet, [], [dict(file='cycle/recipe.sh')], payload)
    assert payload['state']=='BLOCKED' and result['status']=='blocked' and result['result'] is None
    assert result==json.loads(payload['receipt'])['cycle']==json.loads((folder/'outcome.json').read_text())
    assert result['release']==cycle.RELEASE and result['log']==kit.sha(folder/'build.log')
    assert detail in result['summary'] and detail in payload['text'] and 'make: ***' not in result['summary']
    assert not relay.lab.pending
    if name!='burst':
        assert (folder/'build.log').read_bytes()==raw


def helpers(rejects):
    import cycle
    import edit_rules
    assert 'No comments' in cycle.GUIDANCE and 'exp >>= 1;' in cycle.GUIDANCE
    files=cycle.render({})
    for helper in cycle.editable_helpers(dict(stage=5)):
        src=files[cycle.source(helper)]
        a,b=cycle.function(src,helper)
        body=src[a:b]
        edit_rules.check(body,helper)
        rejects(lambda:cycle.edit(src,helper,body))
        for prefix in ('// comment\n','/* comment */\n'):
            rejects(lambda:edit_rules.check(prefix+body,helper))
    # A legal change copied from a displayed body must get through the real proposal check.
    packet=dict(cycle=dict(next='crc16',build=dict(stage=3)))
    for helper,old,new in [('int_sqrt','let trial =','let trial: u64 ='),('int_pow','1 as u64','1u64')]:
        src=files['corrected.rs']
        a,b=cycle.function(src,helper)
        body=src[a:b].replace(old,new)
        v=dict(action='edit',helper=helper,body=body,state='REPORTED')
        cycle.check_proposal(v,packet,[],[dict(file='cycle/corrected.rs')])
    print('PASS all five shipped edit bodies, changed proposals, no-op and comment refusals')


def folding(root,rejects):
    from cycle_pilot.build_log import capture
    expected=hashlib.sha256()

    def sequence():
        # 45 seconds x 60 messages x 34 copies. The old cache leaked 17,402,468 bytes.
        for second in range(45):
            for repeat in range(34):
                for number in range(60):
                    line=f'[2026-12-19T00:00:{second:02d}Z WARN  bindgen::ir::ty] invalid type {number:02d} '
                    raw=line.encode().ljust(299,b'x')+b'\n'
                    expected.update(raw)
                    yield raw

    dest=root/'noisy.gz'
    out=BytesIO()
    capture(dest,sequence(),out)
    with gzip.open(dest,'rb') as source:
        assert hashlib.file_digest(source,'sha256').digest()==expected.digest()
    display=out.getvalue()
    assert display.count(b'WARN  bindgen::')==60 and b'Folded 91740 ' in display and len(display)<20000

    # Fill the bounded cache with different bodies. Later duplicates must still fold.
    header=b'[2026-12-19T00:00:01Z WARN  bindgen::'
    tail=header+b'ir] final line\n'
    other=header+b'ty] final line\n'
    compiler=b'warning: real compiler diagnostic\n'
    data=b''.join(header+b'ir] '+str(i).encode()+b'\n' for i in range(5000))
    data+=tail*80+other+compiler*2
    out=BytesIO()
    dest=root/'overflow.gz'
    rejects(lambda:capture(dest,BytesIO(data),out))
    assert gzip.decompress(dest.read_bytes())==data
    assert out.getvalue().count(tail)==1 and other in out.getvalue() and out.getvalue().count(compiler)==2
    print('PASS 27,540,000-byte time-varying replay, lossless gzip, cache eviction and late warnings')


def run(root,rejects):
    from cycle_pilot.build_log import diagnose
    for name,text,detail in image_failures(root):
        receipt(root,name,text,detail)
    receipt(root,'burst','late output\n','Build output exceeds budget')
    for cause in ['a.c:12:9: fatal error: missing.h', 'ld.lld: error: undefined symbol: foo',
                  'ld: cannot find -lfoo', 'a.o: multiple definition of foo',
                  'error[E0425]: cannot find value']:
        assert diagnose(2,'warning: earlier\n'+cause+'\nmake: *** [Makefile:2: image] Error 2').startswith(
            'Builder exit 2 · '+cause)
    assert 'Error 2' in diagnose(2,'make: *** [Makefile:2: image] Error 2')
    assert diagnose(1,'HOLD · gate\nexample.c:2: error: later').startswith('Builder exit 1 · HOLD · gate')
    assert diagnose(0,'x.o: undefined reference to foo')
    print('PASS image error receipts, stop priority, make fallback and the final output limit')
    helpers(rejects)
    folding(root,rejects)
