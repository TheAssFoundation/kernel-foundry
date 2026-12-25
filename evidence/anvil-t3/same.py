"""Do stored test benches still get the same answers from the C with today's driver? same.py N SEED (no model, nothing stored)."""
import json,random,sqlite3,sys,tempfile,multiprocessing; from pathlib import Path
sys.path.insert(0,'.')
from anvil import oracle as O, store as S, census
class Read(S.Store):
    def __init__(self,root): self.root=Path(root)
st=Read('out/anvil/state'); C=Path('out/anvil/corpus/lab'); U=O.Units(C,'out/anvil/objcache'); F={f['key']:f for f in census.load(C)}
def one(a):
    k,h=a; o=st.get_json(h); c=o['contract']; rec=F[k]
    with tempfile.TemporaryDirectory(dir='/tmp/opencode') as w:
        w=Path(w); cl=O.Closure(U,rec,w); cl.names,cl.shims,cl.traps=o['units'],o['shims'],o['traps']; cl.expose=o.get('expose'); (w/'shim.c').write_text(cl.shim_source()); (w/'d.c').write_text(O.generate(c,'kc_'+O.ENTRY+rec['name']))
        ok,u,e=O.link(U,cl.objects('plain'),[*O.linkflags(c),w/'d.c',w/'shim.c'],w/'d',w,'plain')
        if not ok: return k,'link '+e[-200:]
        vs=[bytes.fromhex(x) for x in o['held']]; (w/'v').write_bytes(O.vectors.pack(vs)); out=O.run_driver(w/'d',w/'v',w/'o',len(vs))
        bad=[(x,y) for x,y in zip(out,o['held_expected']) if y!='~' and x!=y and (x,y)!=('!bug','!trap')]; return k,(len(bad),len(vs),bad[:1]) if bad else 'same'
if __name__=='__main__':
    d=sqlite3.connect('file:out/anvil/state/anvil.sqlite?mode=ro',uri=True); r=[(k,json.loads(x)['oracle']) for k,x in d.execute("select key,data from items where state='translate:claude' order by key")]
    r=random.Random(int(sys.argv[2])).sample(r,int(sys.argv[1]))
    with multiprocessing.get_context('fork').Pool(12) as p: out=list(p.imap_unordered(one,r))
    print(sum(x[1]=='same' for x in out),'of',len(out),'same'); [print(x) for x in out if x[1]!='same'][:8]
