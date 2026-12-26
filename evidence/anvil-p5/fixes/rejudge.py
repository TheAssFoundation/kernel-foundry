import json,sqlite3,sys,os,tempfile,collections as C,multiprocessing as mp
from pathlib import Path
from compression import zstd
sys.dont_write_bytecode=True; sys.path.insert(0,'.')
from anvil import oracle as O,check,census,layout,pool
S=Path('out/anvil/state'); L=Path('out/anvil/corpus/lab'); raw=lambda h: zstd.decompress((S/'cas'/h[:2]/(h+'.zst')).read_bytes())
F={f['key']:f for f in census.load(L)}
def one(k):
    db=sqlite3.connect(f'file:{S}/anvil.sqlite?mode=ro',uri=True); s,d=db.execute('select state,data from items where key=?',(k,)).fetchone(); d=json.loads(d)
    with tempfile.TemporaryDirectory(dir='/tmp/opencode/p5fix') as T:
        os.environ['ANVIL_SCRATCH']=T; w=Path(T)/'a'; w.mkdir(); q=Path(T)/'b'; q.mkdir()
        try:
            U=O.Units(L,'/tmp/opencode/p5fix/objs'); o=pool.make_oracle(U,F[k],w,k); v=check.check(o,U,F[k],raw(d['result']['rust']).decode(),q,mutants=0); return k,s,v['verdict'],v.get('stage'),(v.get('feedback') or '')[:1500]
        except Exception as e: return k,s,'error',type(e).__name__,str(e)[:300]
if __name__=='__main__':
    ks=[x[0] for x in json.load(open('out/anvil/p5-long-lines.json'))]; r=[]
    with mp.get_context('fork').Pool(6,maxtasksperchild=20) as p:
        for x in p.imap_unordered(one,ks): r.append(x); json.dump(r,open('rejudge.json','w'),indent=0)
    print(len(r),C.Counter((x[1],x[2],x[3]) for x in r))
