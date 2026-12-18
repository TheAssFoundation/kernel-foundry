"""Read-only negative controls. Synthetic KVM fixtures test parsing only."""
import copy,re
from check import *
import lab
def rejected(f,*args):
    try:f(*args)
    except (ValueError,RuntimeError,KeyError):return
    raise ValueError('accepted negative control')
def run():
    d=read(T/'01-reference.json')
    raw=(T/d['log']).read_bytes()
    slot=d['slot'];tag=d['tag']
    need(serial(raw,slot,tag)==d['result'],'initial')
    t=tag.encode()
    seq=raw.splitlines(keepends=True)
    r=next(i for i,x in enumerate(seq) if b'KF ROUND' in x)
    variants={
        'tampered job':raw.replace(t,b'0'*24),
        'missing PID 1':raw.replace(b'pid=1 ',b'pid=8 '),
        'width':raw.replace(b'width=2',b'width=11'),
        'hash':raw.replace(b'b435f623',b'b435f624'),
        'one pi digit':raw.replace(b'31415926',b'31415927',1),
        'restart':raw.replace(b'reboot: Restarting system',b''),
        'taint':raw.replace(b'TAINT value=0',b'TAINT value=1'),
        'kmsg':raw+b'KF KMSG missing line\n',
        'cutoff':raw[:len(raw)//2],
        'reordered rounds':b''.join(seq[:r]+[seq[r+1],seq[r]]+seq[r+2:]),
        'missing round':b''.join(seq[:r]+seq[r+1:]),
        'duplicate round':b''.join(seq[:r]+seq[r: r+1]+seq[r:]),
        'conflicting summary':raw+b'KF SUMMARY status=2\n',
        'duplicate serial':raw+raw,'panic':raw+b'Kernel panic\n',
        'late warning':raw+b'WARNING: bad\n',
        'exit signal':raw.replace(b'code=0 signal=0',b'code=0 signal=6'),
        'wrong release':raw.replace(b'7.3.8-kf-pair',b'7.3.9-kf-pair'),
        'missing math':raw.replace(b'int_pow=65536',b'int_pow=65535'),
        'after reset':raw+b'BUG: failure\n',
    }
    for k,v in variants.items():
        need(v!=raw,k)
        rejected(serial,v,slot,tag)
    print('Rejected',len(variants),'serial changes',', '.join(variants))
    caps=dict(kvm=True,cpus=2,hostcpus=4,ram=3072,hostram=6144)
    state=dict(phase='open',mcp=True,guard=False,engine=[],now=100,heartbeat=99,worker=None,queue=[],bundle=BUNDLE,coverage=read(D/'coverage.json'),resources=caps)
    lab.check_status(state,True)
    cases=[dict(guard=True),dict(phase='paused'),dict(engine=['UnrealEditor']),dict(worker={'id':1}),dict(queue=[1]),dict(mcp=False),dict(heartbeat=91),dict(bundle='wrong'),dict(resources=dict(caps,kvm=False)),dict(resources=dict(caps,ram=3073)),dict(resources=dict(caps,cpus=3))]
    for change in cases:rejected(lab.check_status,dict(state,**change),True)
    print('Rejected',len(cases),'unavailable or over-budget lab states')
    for target in ('candidate','corrected'):
        jid='aabbcc123456'
        j=dict(id=jid,actor='codex',kind='compare',mode='kvm',target=target,bundle=BUNDLE,state='complete',plan=[],attempts=[],done=[],head='fixture',summary=dict(boots=2,digest=oracle()[1],widths=[2] if target=='candidate' else [2,11],promotion='HOLD'))
        logs=[]
        for i,name in enumerate(['01-reference','02-candidate' if target=='candidate' else '03-corrected']):
            x=read(T/(name+'.json'));s=dict(x['slot'],rounds=2,layer='kvm',mb=12)
            lines=(T/x['log']).read_bytes().splitlines(keepends=True)
            lim=f"KF LIMITS tag={x['tag']} cpu=200000/100000 memory=3221225472 affinity=2 layer=kvm arm={s['arm']}\n".encode()
            data=lim+b''.join(z.replace(b'of=8',b'of=2').replace(b'mib=64 ',b'mib=24 ') for z in lines if not re.search(br'KF ROUND .*round=[3-8]',z))
            image='a'*64
            j['plan'].append(s);logs.append(data)
            j['attempts'].append(dict(status='verified',exit=0,forced_stop=False,slot=s,step=i+1,tag=x['tag'],sha256=sha(data),limits=caps,image=image,command=[image]))
            j['done'].append(dict(x['result'],rounds=2,layer='kvm'))
        lab.accept(j,target,jid,logs)
        rejected(lab.accept,j,target,jid,logs[::-1])
        for mod in (dict(status='failed'),dict(forced_stop=True),dict(exit=2),dict(sha256='x'),dict(step=2)):
            bad=copy.deepcopy(j);bad['attempts'][0].update(mod)
            rejected(lab.accept,bad,target,jid,logs)
        print('Synthetic adapter parser',target,'accepted fixture and rejected six invalid inputs. Zero KVM credit.')
if __name__=='__main__':run()
