# SPDX-License-Identifier: GPL-2.0-only
"""Sort every verified translation by what a real kernel link needs. Reads only. Usage: candidates.py [OUT.json]"""
import sqlite3,json,re,sys,collections as C
from pathlib import Path
from compression import zstd
A=Path('out/anvil'); L=A/'corpus/lab'
rec={}
for line in zstd.decompress((L/'census.jsonl.zst').read_bytes()).splitlines():
    r=json.loads(line); rec[r.get('key') or r['id']]=r
nm=C.defaultdict(list)
for l in (L/'vmlinux.nm').read_text().splitlines():
    p=l.split()
    if len(p)==4: nm[p[3]].append((p[2],int(p[1],16)))
ks=[k for k in rec][:1]; r0=rec['lib/math/int_pow.c::int_pow']; print({k:str(v)[:120] for k,v in r0.items()},file=sys.stderr)
db=sqlite3.connect(f'file:{A}/state/anvil.sqlite?mode=ro',uri=True)
def blob(h):
    for p in (A/'state/cas'/h[:2]/h, A/'state/cas'/h[:2]/h[2:], A/'state/cas'/h, A/'state/cas'/h[:2]/(h+'.zst'), A/'state/cas'/h[:2]/(h[2:]+'.zst')):
        if p.exists():
            b=p.read_bytes(); return (zstd.decompress(b) if b[:4]==b'\x28\xb5\x2f\xfd' else b).decode()
    raise KeyError(h)
def cut(s): return re.sub(r'//[^\n]*|/\*.*?\*/','',s,flags=re.S)
out=[];tot=C.Counter()
for k,d in db.execute("select key,data from items where state='verified'"):
    d=json.loads(d); f,n=k.split('::',1); r=d['result']; s=cut(blob(r['rust'])); q=dict(key=k)
    if f.startswith(('scripts/','tools/')): tot['host program']+=1; continue
    if f.endswith('.h'): tot['header function']+=1; q['cls']='header'; out.append(q); continue
    ext=' '.join(re.findall(r'extern\s+"C"\s*\{(.*?)\n\s*\}',s,re.S)); fns=re.findall(r'\bfn\s+(\w+)',ext); sts=re.findall(r'\bstatic\s+(?:mut\s+)?(\w+)',ext)
    here=nm.get(n,[])
    glob_=any(t=='T' for t,_ in here); q.update(size=max([z for _,z in here],default=0),glob=glob_,fns=fns,statics=sts,asm='asm!' in s,panic=r.get('can_panic'),lines=r.get('lines'),distinct=d['stats'].get('distinct_outputs'),killed=r.get('killed'))
    if not here: c='not in the image (inlined or dropped)'
    elif len(here)>1: c='name used more than once'
    else:
        lf=[x for x in fns+sts if not any(t in 'TDBRVW' for t,_ in nm.get(x,[]))]; q['local_refs']=lf
        kind='global' if glob_ else 'static'
        c=f'{kind}, self-contained' if not fns+sts else f'{kind}, uses only global symbols' if not lf else f'{kind}, uses file-local symbols'
        if q['asm']: c+=', has assembly'
    q['cls']=c; tot[c]+=1; out.append(q)
for c,n in tot.most_common(): print(n,c)
print(sum(tot.values()),'verified')
if len(sys.argv)>1: json.dump(out,open(sys.argv[1],'w'))
