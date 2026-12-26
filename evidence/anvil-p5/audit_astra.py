# SPDX-License-Identifier: GPL-2.0-only
"""Two claims of the conversion plan, measured on the live results (read only): header functions with several expansions, and
result lines so long that the driver left fields out. Usage: audit_astra.py variants|lines"""
import sys,json,re,hashlib,sqlite3,collections as C,multiprocessing as mp
from pathlib import Path
from compression import zstd
sys.dont_write_bytecode=True; sys.path.insert(0,'.')
L=Path('out/anvil/corpus/lab'); S=Path('out/anvil/state')
NOISE=re.compile(rb'__UNIQUE_ID_\w+|__key(\.\d+)?|(?<=[A-Za-z_])_?\d{2,}\b|^# .*$',re.M)
def unit(row):
    from anvil.census import analyse,load_i
    t=load_i(L,row['i']); o=[]
    try: u=analyse(str(L),row)
    except Exception as e: return [(None,str(e)[:80],row['obj'])]
    for f in u['functions']:
        if f['file'].endswith('.h'): o.append(((f['file'],f['name'],f['line']),hashlib.sha1(b' '.join(NOISE.sub(b'',t[f['start']:f['stop']]).split())).hexdigest()[:12],row['obj']))
    return o
def blob(h): return json.loads(zstd.decompress((S/'cas'/h[:2]/(h+'.zst')).read_bytes()))
def long(a):
    k,s,d=a; o=blob(json.loads(d)['oracle']); e=o['tune_expected']+o['held_expected']; m=max(map(len,e),default=0)
    n=len(o['tune'])!=len(o['tune_expected']) or len(o['held'])!=len(o['held_expected'])
    return k,s,m,sum(len(x)>=3700 for x in e),len(e),n
if __name__=='__main__':
    ctx=mp.get_context('fork')
    if sys.argv[1]=='variants':
        rows=[json.loads(l) for l in (L/'tu.jsonl').read_text().splitlines()]; v=C.defaultdict(lambda:C.defaultdict(list)); bad=0
        with ctx.Pool(5) as p:
            for r in p.imap_unordered(unit,rows):
                for i,h,o in r:
                    if i is None: bad+=1; continue
                    v[i][h].append(o)
        m={i:x for i,x in v.items() if len(x)>1}
        print('header functions',len(v),'with more than one body',len(m),'units unread',bad)
        st=dict(sqlite3.connect(f'file:{S}/anvil.sqlite?mode=ro',uri=True).execute('select key,state from items')); print(C.Counter(st.get(f'{i[0]}::{i[1]}',st.get(f'{i[0]}::{i[1]}@{i[2]}','?')) for i in m))
        out=[dict(key=f'{i[0]}::{i[1]}',line=i[2],bodies=[(h,len(u),u[:3]) for h,u in x.items()]) for i,x in m.items()]; json.dump(out,open('out/anvil/p5-variants.json','w'),indent=0)
        for o in out[:14]: print(o['key'],[(n,u[0]) for h,n,u in o['bodies']][:4])
    else:
        rows=sqlite3.connect(f'file:{S}/anvil.sqlite?mode=ro',uri=True).execute("select key,state,data from items where state in('verified','weak')").fetchall()
        with ctx.Pool(5) as p: r=list(p.imap_unordered(long,rows,chunksize=50))
        cut=[x for x in r if x[3]]; print(len(r),'results; count mismatch',sum(x[5] for x in r),'; with lines of 3700+ bytes',len(cut),C.Counter(x[1] for x in cut),'longest',max(x[2] for x in r))
        json.dump(cut,open('out/anvil/p5-long-lines.json','w')); print([(x[0],x[2],x[3],x[4]) for x in cut[:10]])
