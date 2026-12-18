"""Import one operator-produced distro boot receipt and its unedited local evidence."""
from pathlib import Path
import re,uuid
from check import need,read,PIN
REQUIRED=('console','journal','dmesg','units','modules','package','math','shutdown','identity','initramfs')
OK=('multi_user','module_roundtrip','package_installed','package_removed','initramfs_hook','depmod','clean_shutdown','pid1_systemd','no_unresolved_diagnostics')
ZERO=('failed_units','warnings','errors','taint','qemu_exit','unexpected_differences','crashes')
HASHES=('config','image','rootfs','initramfs','source','native_package','compiler_manifest','object')
def credit(rows,path,ledger):
    p=Path(path)
    d=read(ledger.safe(p))
    dist,arm,boot=d['distro'],d['arm'],d['boot']
    need(dist in ('debian','arch','fedora') and arm in ('stock','foundry') and type(boot) is int and boot in (1,2),'invalid boot')
    key=f'BOOT-{dist}-{arm}-{boot}'
    need(d['revision']==PIN and d['accel'] in ('kvm','tcg') and d['release'].startswith('7.3.8') and d['snapshot'].strip(),'pin or version')
    need(d['boot_id']==str(uuid.UUID(d['boot_id'])) and uuid.UUID(d['boot_id']).int and re.fullmatch('[0-9a-f]{24}',d['tag']),'boot ID or tag')
    need(all(re.fullmatch('[a-f0-9]{64}',d['hashes'][k]) and int(d['hashes'][k],16) for k in HASHES),'missing identity hash')
    need(all(d['checks'][k] is True for k in OK) and all(type(d['checks'][k]) is int and d['checks'][k]==0 for k in ZERO),'failing check or diagnostic')
    need(d['width'] in (2,11) and d['width']==d['expected_width'] and (arm!='stock' or d['width']==2),'unexpected signed width')
    need(d['matches']=={k:1262673 for k in ('int_pow','int_sqrt','num_digits')},'incomplete math checks')
    need(set(d['logs'])==set(REQUIRED),'missing or unknown log')
    evidence=[str(p)];bodies={};hashes=set()
    for k in REQUIRED:
        item=d['logs'][k];name=p.parent/item['file']
        need(Path(item['file']).name==item['file'] and str(name) not in evidence,'separate flat logs required')
        f=ledger.safe(name)
        need(f.is_file() and f.stat().st_size>0 and ledger.digest(f)==item['sha256'],'log integrity '+k)
        b=f.read_bytes().decode('utf-8')
        need(b.strip() and item['sha256'] not in hashes,'blank or reused log '+k)
        bodies[k]=b;hashes.add(item['sha256']);evidence.append(str(name))
    text=bodies['console'].replace('\r','')
    first=f"KF_DISTRO_BEGIN {d['tag']} {d['boot_id']} {d['release']}"
    last=f"KF_DISTRO_END {d['tag']} status=0"
    lines=[z.strip() for z in text.splitlines() if 'KF_DISTRO_' in z]
    need(lines==[first,last] and 'reboot: Power down' in text.split(last)[-1],'guest identity, end or power-down witness')
    need(all(x in bodies['identity'] for x in (d['boot_id'],d['release'],d['hashes']['config'],d['hashes']['image'])),'identity cross-check')
    need(not re.search(r'(?im)\b(?:warning:|error:|bug:|oops:|kernel panic|call trace:|KASAN:|UBSAN:|soft lockup|hard LOCKUP|out of memory:|cut here|segfault|general protection fault|blocked for more than)',text+'\n'+bodies['journal']+'\n'+bodies['dmesg']),'possible runtime diagnostic')
    need(all(k+'=1262673' in bodies['math'] for k in d['matches']) and 'width='+str(d['width']) in bodies['math'],'comparator log')
    lastrows=ledger.latest(rows)
    need(lastrows.get(key,{}).get('state')!='DONE','already accepted')
    for row in rows:
        if not row['case'].startswith('BOOT-') or row['state']!='DONE':continue
        old=read(ledger.P/row['artifacts'][0]['path'])
        need(all(old[k]!=d[k] for k in ('tag','boot_id')) and old['logs']['console']['sha256']!=d['logs']['console']['sha256'],'reused boot')
        if row!=lastrows[row['case']]:continue
        need(all(old['hashes'][k]==d['hashes'][k] for k in ('source','config','compiler_manifest')) and d['accel']==old['accel'],'different campaign')
        if old['distro']==dist:
            need(old['snapshot']==d['snapshot'] and d['hashes']['rootfs']==old['hashes']['rootfs'],'different base rootfs')
        if old['arm']==arm:
            need(old['release']==d['release'] and old['width']==d['width'] and all(old['hashes'][k]==d['hashes'][k] for k in ('image','object')),'arm changed')
            if old['distro']==dist:
                need(old['hashes']==d['hashes'] and old['disk_id']==d['disk_id'],'the disk or artifacts changed on reboot')
        else:need(old['hashes']['image']!=d['hashes']['image'] and old['hashes']['object']!=d['hashes']['object'],'indistinguishable arms')
    need(isinstance(d['disk_id'],str) and d['disk_id'].strip(),'disk id')
    ledger.add(rows,key,'DONE','collector',f"{dist} {arm} boot {boot} · {d['accel']} · {d['boot_id']} · structured checks passed. Validate the raw logs in peer review.",evidence)
