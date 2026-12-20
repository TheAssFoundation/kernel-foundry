"""Read-only audit of the selected build. Only the mutation uses a disposable copy."""
import json, re, sys, tempfile
from pathlib import Path
pilot=Path(__file__).resolve().parents[2]/'cycle/pilot'
sys.path.insert(0,str(pilot))
import audit as a


def test(root):
    out=root/'out'; folders=[out/str(n)/'corrected' for n in [1,2]]
    first,second=folders
    a.need(a.h(root/'pilot/base.config')=='034e36f0204e45be3663e7df16dc2e602543131b384a8a3ebfba97237f66d984','Changed negative control')
    a.need('CONFIG_RUST=y' not in (root/'pilot/base.config').read_text(),'Negative control enabled Rust')
    config=out/'new.config'
    a.need('CONFIG_RUST=y' in config.read_text().splitlines(),'Native Rust disabled')
    src=(root/'pilot/corrected.rs').read_bytes();a.need(src==(pilot/'corrected.rs').read_bytes(),'Different source')
    code=re.sub(rb'(?m)^#!\[no_std\]\n',b'',src)
    unit='lib/math/foundry_math.o'
    def check_unit(name):a.need(name==unit,'Wrong unit')
    for folder in folders:
        for file,pin in [('linked.json','864b2aceb0ee4b7758001a854953539df84247d4adf86c7c3948facf8146bf46'),('members.json','ff06fbbcbf89f83bff08ed8524ccab1b67daeb9ce216b44a90e7e8072db76c95')]:
            a.need(a.h(folder/file)==pin,'Different archive or link receipt')
        record=json.loads((folder/'linked.json').read_bytes());members=json.loads((folder/'members.json').read_bytes())
        a.need(members.count(unit)==1 and len(members)==record['members'],'Archive membership')
        k=json.loads((folder/'foundry_math.o.kbuild.json').read_bytes())
        a.need(k['files']['/work/linux-7.3.8/lib/math/foundry_math.rs']==a.sha(code),'Kbuild source')
        a.need(k['config_sha256']==a.h(config)==record['config'],'Kbuild config')
        a.need(k['object_sha256']==a.h(folder/'foundry_math.o')=='32592fe8c3452e3b5e333fafa0ad663be46ec952bcfa4d697b43e0ae7dd660b9','Object changed')
        a.need(not re.search('warning:|error:',(folder/'build.log').read_text(),re.I),'Review diagnostics')
    a.image=first/'vmlinux';obj=first/'foundry_math.o'
    a.need(a.h(a.image)==record['vmlinux'] and a.h(first/'image.bzImage')==record['image'],'Changed ELF or boot image')
    expected=next(i for i in record['rust'] if i['name']=='int_sqrt')
    def verify(obj,name):
        check_unit(name)
        a.need(a.verify_obj(obj,'.text','int_sqrt',True)==expected,'Symbol mismatch')
    verify(obj,unit)
    with tempfile.TemporaryDirectory() as d:
        other=Path(d)/'foreign.o';other.write_bytes(obj.read_bytes())
        mutant=Path(d)/'changed.o';raw=bytearray(obj.read_bytes());raw[a.sections(obj)['.text'][2]+a.symbol(obj,'int_sqrt')[0]]^=1;mutant.write_bytes(raw)
        for file,name,reason in [(other,'lib/math/foreign.o','Wrong unit'),(mutant,unit,'int_sqrt opcode mismatch')]:
            try:verify(file,name)
            except ValueError as exc:a.need(str(exc)==reason,str(exc));print('Rejected',reason)
            else:raise ValueError('Uncaught change')
    print('Linked',expected,'members',len(members),'image',record['image'])
    print(next(line.strip() for line in a.read('readelf','-n',a.image).splitlines() if 'Build ID:' in line))
if __name__=='__main__':test(Path(sys.argv[1]).resolve(strict=True))
