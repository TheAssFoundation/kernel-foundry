# SPDX-License-Identifier: GPL-2.0-only
from pathlib import Path as P
import hashlib,json,sys,shutil
root=P('out')
def need(ok,why):
    if not ok:raise ValueError(why)
def sha(p):return hashlib.file_digest(p.open('rb'),'sha256').hexdigest()
def finish():
    arms={}
    for arm in ['reference','candidate','corrected']:
        a,b=[root/n/arm for n in ('1','2')]
        x,y=[json.loads((d/'linked.json').read_bytes()) for d in (a,b)]
        need(x==y,f'Non-reproducible {arm} build')
        for obj in a.glob('*.o'):
            need(sha(obj)==sha(b/obj.name),'Rust object changed across trials')
        for d in (a,b):
            if d==b:
                (d/'image.bzImage').unlink()
                (d/'vmlinux').unlink()
        arms[arm]=x
    ref=arms['reference']
    for arm in arms.values():
        need(all(arm[k]==ref[k] for k in ('config','probe','flags')),'cross-arm configuration or probe drift')
    need(len({a['image'] for a in arms.values()})==3,'not three distinct arms')
    (root/'manifest.json').write_text(json.dumps(dict(arms=arms,trials=2,stage=int(sys.argv[1]),promotion='HOLD'),sort_keys=True))

if __name__=='__main__':
    try:
        finish()
    except Exception as exc:
        raise SystemExit('HOLD · trial comparison · '+str(exc))
