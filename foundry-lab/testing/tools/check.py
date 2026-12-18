"""Offline replay for the included controls. Reads data only, no build or controller calls."""
from pathlib import Path
import csv,hashlib,json,re,math,collections,functools
from decimal import Decimal,localcontext
ROOT=Path(__file__).resolve().parents[1]
R=ROOT/'records'
T=R/'tcg'
D=R/'diagnostic'
BUNDLE='636db359b2c64ccaa62daea6b2b379c321505f35637ac62d5c284ee240c8b635'
PIN='d28b6e035e0ee1b57fb2d8ede341bc3f9dc589e8'
ARCHIVE='1f9f59daa618127c2728fa8bed783c065a8271f5f1eb2ddfb66ad16d6c0326e6'
def read(p):return json.loads(p.read_bytes())
def sha(b):return hashlib.sha256(b).hexdigest()
def need(t,msg):
    if not t:raise ValueError(msg)
def pi(p):
    with localcontext() as c:
        c.prec=p
        a,b,t,k=Decimal(1),1/Decimal(2).sqrt(),Decimal('.25'),1
        for i in range(10):
            z=(a+b)/2
            b=(a*b).sqrt()
            t-=k*(a-z)**2
            a,k=z,k*2
        return format((a+b)**2/(4*t),'f').replace('.','')[:129]
@functools.lru_cache(maxsize=1)
def oracle():
    a=pi(180)
    need(len(a)==129 and a==pi(240),'AGM stability')
    x,h,m=0x5a32419b,0,2**64
    for i in range(262144):
        x=(x*6364136223846793005+1442695040888963407)%m
        h=((h+pow(x,i%64,m))%m ^ math.isqrt(x))
        h=(h+len(str(x&0x7fffffff)))%m
    d='%016x'%h
    g=read(D/'oracle.json')
    need(a==g['pi'] and d==g['digest'],'independent oracle disagreement')
    return a,d
def serial(raw,slot,tag,caps=None):
    arm,cores,rounds,mb=(slot[k] for k in ('arm','cores','rounds','mb'))
    need(re.fullmatch('[a-f0-9]{24}',tag) and arm in ('reference','candidate','corrected'),'tag/arm')
    need(0<cores<=64 and 0<rounds<=16 and mb>0,'limits')
    text=raw.decode('utf-8').replace('\r','')
    need('\x00' not in text and not re.search(r'(?i)\b(?:BUG:|WARNING:|ERROR:|Oops:|Kernel panic|Call Trace:|general protection fault|soft lockup|hard LOCKUP|KF PAUSED|KF FAIL|KF ERROR|KF KMSG|KF RUNTIME BLOCKED|qemu-system-x86_64:|KCSAN:|level=(?:error|warning|fatal)|KASAN:|UBSAN:|out of memory:|segfault|cut here|rcu: INFO:|blocked for more than)',text),'suspicious serial message')
    lines=[re.sub(r'^\[\s*\d+\.\d+\]\s*','',z).strip() for z in text.splitlines()]
    pi_digits,digest=oracle()
    def one(key,pat):
        rows=[(i,s) for i,s in enumerate(lines) if s.startswith(key)]
        need(len(rows)==1,'count '+key)
        i,s=rows[0]
        m=re.fullmatch(pat,s)
        need(m,key+' mismatch')
        return i,m
    need(not any(s.startswith(('KF NESTED','KF OUTER')) for s in lines),'unexpected nested boot')
    if caps is not None:
        ix,m=one('KF LIMITS',fr'KF LIMITS tag={tag} cpu=(\d+)/(\d+) memory=(\d+) affinity=(\d+) layer=kvm arm={arm}')
        q,p,r,c=map(int,m.groups())
        need(slot['layer']=='kvm' and 0<q<=p*caps['cpus'] and 0<r<=caps['ram']*1048576 and cores<=c<=caps['cpus'],'host ceiling')
    else:
        need(slot['layer']=='tcg' and not any(s.startswith('KF LIMITS') for s in lines),'uncontrolled layer')
        ix=-1
    width=11 if arm=='corrected' else 2
    s,m=one('FOUNDRY_TIMING',fr'FOUNDRY_TIMING calls=786432 digest={digest} ns=([1-9]\d*) width={width}')
    f,_=one('FOUNDRY:',r'FOUNDRY: int_pow=65536 int_sqrt=65536 num_digits=65536 upstream_vectors=30 PASS')
    ixbegin,boot=one('KF BEGIN',fr'KF BEGIN tag={tag} pid=1 release=7\.3\.8-kf-pair cpus={cores} usable=(\d+)')
    need(int(boot[1])>(64+cores*mb)*1048576,'guest RAM')
    marks=[]
    for alg in ('BBP','MACHIN','EULER'):
        pos,v=one('KF6_'+alg+' ',r'KF6_'+alg+r' [^=\n]*=.*?value=(\d+)(?: checksum=\d+)?')
        need(v[1][:129]==pi_digits and lines[pos].count('value=')==1,'pi digits '+alg)
        marks.append(pos)
    mch,_=one('KF6_MACHIN_DONE','KF6_MACHIN_DONE')
    eul,_=one('KF6_EULER_DONE','KF6_EULER_DONE')
    child,_=one('KF CHILD','KF CHILD /euler code=0 signal=0')
    rounds_got=[i for i,z in enumerate(lines) if z.startswith('KF ROUND')]
    expect=[f'KF ROUND tag={tag} round={j} of={rounds} workers={cores} mib={cores*mb} atomic={32768*cores}' for j in range(1,rounds+1)]
    need([lines[i] for i in rounds_got]==expect,'round sequence')
    t,_=one('KF TAINT','KF TAINT value=0')
    h,_=one('KF SUMMARY',f'KF SUMMARY tag={tag} status=0 errors=0 warnings=0')
    r,_=one('KF RESTART',f'KF RESTART tag={tag}')
    end,_=one('reboot: Restarting system','reboot: Restarting system')
    need(ix<s<f<marks[0]<marks[1]<mch<ixbegin<marks[2]<eul<child<rounds_got[0]<=rounds_got[-1]<t<h<r<end,'event order')
    return dict(arm=arm,layer=slot['layer'],width=width,digest=digest,ns=int(m[1]),pi_places=128,workers=cores,rounds=rounds,errors=0,warnings=0)
def main():
    pin=R/'pin'
    info=read(pin/'remote.json')
    need(info['sha']==PIN,'pin')
    paths={v['path']:v for v in info['entries'] if v['type']=='blob'}
    n=0
    for p in pin.rglob('*'):
        if not p.is_file() or p==pin/'remote.json':continue
        v=paths[p.relative_to(pin).as_posix()]
        raw=p.read_bytes()
        need(v['size']==len(raw) and v['sha']==hashlib.sha1(b'blob %d\0'%len(raw)+raw).hexdigest(),'git blob '+str(p))
        n+=1
    need(n==45,'pin count')
    print('Git objects',n,'match the saved tree index for',PIN)
    c=R/'comparison'
    for p,expected in [(c/'control-1.exit',2),(c/'control-2.exit',0),(c/'independent.exit',0),(R/'checks/lab-offline.exit',0),(R/'checks/research-replay.exit',0)]:need(int(p.read_text())==expected,str(p))
    ids=read(c/'identity.json')
    for name,v in ids.items():
        if name.endswith('.o'):need(sha((c/'objects'/(name.replace('/','_')+'.bin')).read_bytes())==v,name)
    need(ids['b/.config']==sha((c/'local-kernel.config').read_bytes()),'config')
    need(read(pin/'evidence/7.3.8/candidate/candidate.json')['object_sha256']==ARCHIVE,'archive')
    need(ids['rust-a/candidate.o']==ids['rust-b/candidate.o']!=ARCHIVE,'identity finding changed')
    w=read(c/'width.json')
    need(w['cases_per_symbol']==read(c/'original-pairs.json')['cases_per_symbol']==1262673 and w['unexpected']==w['C_parity_disagreements']==0 and w['INT_MIN_occurrences']==23 and w['INT_MIN_width_C_parity_corrected_decimal']==[2,2,11,len(str(-2**31))] and w['math_mismatches_pow_sqrt_digits']==dict(C=[0,0,23],parity=[0,0,23],corrected=[0,0,0]),'width findings')
    print('Tiny object comparisons and INT_MIN exception reproduced in receipts. Archive identity remains OPEN.')
    config=read(D/'coverage.json')
    plan=read(T/'plan.json')
    rootfs=read(D/'rootfs.json')
    with (D/'members.csv').open() as fp:members=collections.Counter(x['language'] for x in csv.DictReader(fp))
    need(dict(members)==config['archives'] and sum(members.values())==config['members']==1169,'inventory')
    need(config==plan['kernel'] and sha((D/'kernel.config').read_bytes())==config['config'] and rootfs['lab/probe.cpio']==plan['initramfs'] and plan['runtime']==BUNDLE==(D/'runtime.sha256').read_text().strip(),'diagnostic pins')
    need([x['arm'] for x in plan['plan']]==['reference','candidate','corrected','corrected','candidate','reference'],'campaign order')
    print('Pi truncation to 128 places and unsigned call digest independently derived',*oracle())
    seen=set()
    for i,slot in enumerate(plan['plan'],1):
        arm=slot['arm']
        need(slot==dict(arm=arm,cores=2,mb=32,mib=768,rounds=8,layer='tcg'),'TCG plan')
        base=f'{i:02}-{arm}'
        d=read(T/(base+'.json'))
        start=read(T/(base+'.start.json'))
        raw=(T/(base+'.serial')).read_bytes()
        need(all(k in d and d[k]==v for k,v in start.items()) and d['slot']==slot and d['log']==base+'.serial' and d['log_sha256']==sha(raw) and d['image_sha256']==config['images'][arm]==rootfs['lab/'+arm+'.bzImage'] and d['exit_code']==0 and d['tag'] not in seen,'receipt '+base)
        seen.add(d['tag'])
        need(serial(raw,slot,d['tag'])==d['result'],'result '+base)
        print(base,'PASS',d['tag'],'width',d['result']['width'])
    need(read(c/'clean-width.json')==w==read(c/'debug/debug.json'),'clean or assertions drift')
    for p,code in [('comparison/clean',0),('comparison/clean-width',0),('comparison/debug/final',0),('checks/gmp-replay',1),('checks/gmp-public',0),('comparison/flags/targets-3',0),('checks/kconfig',3),('checks/kconfig-2',3)]:
        need(int((R/(p+'.exit')).read_text())==code,p)
    import zipfile
    archive=R/'checks/Kernel-Foundry-GMP-Public.zip'
    need(sha(archive.read_bytes())==(R/'checks/gmp-archive.sha256').read_text().split()[0],'GMP archive')
    with zipfile.ZipFile(archive) as z:
        manifest=z.read('lab/gmp-739/SHA256SUMS')
        need(manifest==(R/'checks/gmp-public.manifest').read_bytes(),'manifest')
        for line in manifest.decode().splitlines():
            h,path=line.split('  ',1)
            need(h==sha(z.read('lab/gmp-739/'+path)),'GMP '+path)
    for sub in ('config','prereq'):
        x=read(R/sub/'resolution.json')
        need(x['seed']==config['config'],'config seed')
        for k,d in x['variants'].items():
            fn=R/sub/(k+'.effective')
            lines=set(fn.read_text().splitlines())
            need(d['config']==sha(fn.read_bytes()) and [o for o in d['requested_y'] if 'CONFIG_'+o+'=y' not in lines]==d['unmet'] and d['eligible']==False,'debug config')
    status=read(R/'intake/claude-status.json')
    need(status['coverage']==config and status['bundle']==BUNDLE and status['phase']=='open' and status['mcp'] and not status['guard'] and not status['worker'] and not status['queue'] and status['now']==status['heartbeat'],'relayed snapshot')
    prev='0'*64
    for i,event in enumerate(reversed(status['events']),1):
        e=dict(event);current=e.pop('chain');need(i==e.pop('n'),'event sequence')
        body=json.dumps(e,ensure_ascii=False,sort_keys=True,separators=(',',':'))
        need(sha((prev+'\n'+body).encode())==current,'event chain '+str(i))
        prev=current
    print('Relayed Claude status matches the pinned diagnostic bundle. Controller events',len(status['events']),'consistent. No actor authentication.')
    print('6 boots, 48 rounds. Protocol verified. No timing credit. Promotion held.')
if __name__=='__main__':main()
