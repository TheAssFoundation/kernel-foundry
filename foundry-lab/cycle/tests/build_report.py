# SPDX-License-Identifier: GPL-2.0-only
"""Recheck retained Kbuild objects and report both trials without keeping large images."""
import base64, collections, json, sys
from pathlib import Path
p=Path(sys.argv[1])
sys.path[:0]=[str(p),str(p.parent/'src'),str(p.parents[1]/'ForgeLab/src')]
from build_log import diagnose
import audit, forge_build as kit
kit.PILOT=p
log=Path('build.log').read_text(errors='replace')
for line in log.splitlines():
    if line.startswith(('Trial ','PASS ','Checked ','Folded ','Reader ')):
        print(line)
    if line.startswith('KF_OBJECT_PAIR '):
        print('Paired object evidence',base64.b64decode(line.split()[1],validate=True).decode())
failure=diagnose(int(sys.argv[2]),log)
if failure:
    print(log[-2400:],file=sys.stderr)
    raise SystemExit(failure)
for arm in ('candidate','corrected'):
    data=json.loads(Path('out/1/check-'+arm+'/objects.json').read_bytes())
    if [o['name'] for o in data['objects']] != (['kf_bbp','int_pow','int_sqrt','num_digits','crc16','crc7_be']
                                               if arm=='candidate' else ['int_pow','int_sqrt','num_digits']):
        raise SystemExit('Incomplete prelink set')
out=Path('out').resolve()
if sys.argv[3]=='full':
    result=kit.verify_build(out,int(sys.argv[4]))
    print('Stage',result['stage'],'paired evidence',result['objcheck'],'manifest',result['manifest'])
    print('Reader compile receipt',json.dumps(result['reader'],sort_keys=True))
    for arm,value in result['images'].items():print(arm,result['config'],value)
# Re-read each retained disassembly against its saved object, including both
# prelink scopes. Summarize spellings independently of the success message.
observed=collections.Counter()
for trial in ('1','2') if sys.argv[3]=='full' else ('1',):
    for arm in ('check-candidate','check-corrected')+(kit.ARMS if sys.argv[3]=='full' else ()):
        folder=out/trial/arm
        objects=sorted(folder.glob('*.o'))
        count={'check-candidate':4,'check-corrected':1,'reference':1}.get(arm,int(sys.argv[4])-1)
        if len(objects)!=count:raise SystemExit('HOLD · incomplete object set '+arm)
        for obj in objects:
            path=folder/(obj.name+'.objcheck.json')
            if json.loads(path.read_bytes())!=json.loads((folder/(obj.name+'.audit.json')).read_bytes()):
                raise SystemExit('HOLD · unequal object receipts '+obj.name)
            dis=obj.with_suffix('.dis').read_text()
            observed.update(audit.instructions(obj,dis))
        print('Agreed',trial,arm,len(objects),'of',count)
print('GNU',audit.read('objdump','--version').splitlines()[0])
print('Observed instructions',json.dumps(observed,sort_keys=True))
used={name.split()[-1] for name in observed}
print('Allowed but unobserved',sorted(audit.ALLOWED-used))
print('Verified',sys.argv[3],'· no ledger or qualification credit · HOLD')
