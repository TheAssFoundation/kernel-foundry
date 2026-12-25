"""How many of the functions in FILE.json get a test bench? gain.py FILE N SEED (no model, nothing stored)."""
import sys,os,json,collections,re,random,sqlite3,multiprocessing,tempfile,shutil,time
sys.path[:0]=['.']
from pathlib import Path
from anvil import census,layout,oracle as O
from anvil.engine import Unsupported
C=Path('out/anvil/corpus/lab');F={f['key']:f for f in census.load(C)};U=O.Units(C,'out/anvil/objcache')
rd=O.run_driver; LOG=[]
def spy(exe,vec,out,n,timeout=None,env=None):
    t=time.time(); r=O.run([exe,vec,out],timeout=timeout or 60,env=env); lines=O.read_lines(out); 
    LOG.append((Path(exe).name,Path(vec).name,n,len(lines),r.code,r.timed_out,round(time.time()-t,1),collections.Counter(l[:9] for l in lines if l[0:1]=='!').most_common(3),(r.err or '')[-300:]))
    return (lines+['!lost']*n)[:n] if r.timed_out or len(lines)!=n else lines
O.run_driver=spy
def one(k):
    LOG.clear(); r=F[k]; w=tempfile.mkdtemp(dir=os.environ.get('ANVIL_SCRATCH','/tmp/opencode')); t=time.time()
    try:
        row=U.rows[r['tu']]; text=census.load_i(C,row['i'])[r['start']:r['stop']].decode('utf8','replace')
        O.build(r,U,w,text,layouts=layout.params(C,row,r) if layout.needed(r) else None); return k,'OK',round(time.time()-t),[]
    except Exception as e: return k,type(e).__name__+' '+str(e)[:120],round(time.time()-t),list(LOG)
    finally: shutil.rmtree(w,ignore_errors=True)
def go(k):
    LOG.clear(); r=F[k]; w=tempfile.mkdtemp(dir='/tmp/opencode'); t=time.time()
    try:
        row=U.rows[r['tu']]; text=census.load_i(C,row['i'])[r['start']:r['stop']].decode('utf8','replace')
        o=O.build(r,U,w,text,layouts=layout.params(C,row,r) if layout.needed(r) else None); return k,'OK '+o['contract']['variant'],round(time.time()-t),[o['stats']]
    except Unsupported as e: return k,str(e)[:200],round(time.time()-t),list(LOG)
    except Exception as e: import traceback; return k,'BUG '+traceback.format_exc()[-600:],round(time.time()-t),list(LOG)
    finally: shutil.rmtree(w,ignore_errors=True)
if __name__=='__main__':
    U=O.Units(C,'/home/gamer/Documents/kernel-foundry/out/anvil/objcache')
    ks=json.load(open(sys.argv[1])); n=int(sys.argv[2]); ks=random.Random(int(sys.argv[3])).sample(ks,min(n,len(ks)))
    with multiprocessing.get_context('fork').Pool(6) as p: out=list(p.imap_unordered(go,ks))
    print(collections.Counter(re.sub(r'\d+%','N%',o[1])[:70] for o in out).most_common(14)); json.dump(out,open('/tmp/opencode/gain.json','w'))
    for o in out:
        if o[1].startswith('BUG'): print(o[0],o[1]); break
