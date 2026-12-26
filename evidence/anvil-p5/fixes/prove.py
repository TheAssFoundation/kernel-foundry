# SPDX-License-Identifier: GPL-2.0-only
"""driver.py stops writing pointer fields into a result line at 3800 bytes (`if(w<3800)`). Which stored results have fields nobody
compared, and does the checker then accept a wrong translation? Reads the live state only."""
import json,sqlite3,sys,re,tempfile,os,collections as C
from pathlib import Path
from compression import zstd
sys.dont_write_bytecode=True; sys.path.insert(0,'.')
S=Path('out/anvil/state'); L=Path('out/anvil/corpus/lab'); db=sqlite3.connect(f'file:{S}/anvil.sqlite?mode=ro',uri=True)
raw=lambda h: zstd.decompress((S/'cas'/h[:2]/(h+'.zst')).read_bytes())
data=lambda k: json.loads(db.execute('select data from items where key=?',(k,)).fetchone()[0])
r=json.load(open('pick.json'))
from anvil import oracle as O,check,census
F={f['key']:f for f in census.load(L)}; n=0
with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
    os.environ['ANVIL_SCRATCH']=T; U=O.Units(L,T+'/o'); from anvil import layout
    for k,s,_,un in r:
        if n==8: break
        d=data(k); rec=F[k]; bw=Path(T)/f'b{n}'; bw.mkdir(); o=O.build(rec,U,bw,census.load_i(L,U.rows[rec['tu']]['i'])[rec['start']:rec['stop']].decode(),k,(layout.params(U.corpus,U.rows[rec['tu']],rec) if layout.needed(rec) else None)); print('route',o['contract']['variant'],'|','longest line now',max(map(len,o['tune_expected'])),'folded',sum(' rest=' in e for e in o['tune_expected']),'valid',sum(e!='~' for e in o['tune_expected'])); src=raw(d['result']['rust']).decode(); name=F[k]['name']; i,path,off,mode=un[-1]
        m=re.search(rf'(pub\s+unsafe\s+extern\s+"C"\s+fn\s+{name}\s*\(([^)]*)\)[^{{]*\{{)',src)
        if not m: continue
        arg=[a.split(':')[0].replace('mut ','').strip() for a in m[2].split(',') if ':' in a][i]
        res=[]
        for label,body in (('stored',src),('sabotaged',src.replace(m[1],m[1]+f'\n    if !({arg} as *const u8).is_null() {{ core::ptr::write_unaligned(({arg} as *mut u8).add({off}) as *mut usize, {arg} as usize + 8); }}\n',1))):
            q=Path(T)/f'{n}{label}'; q.mkdir(); 
            try: v=check.check(o,U,F[k],body,q,mutants=0); res.append(f"{label}: {v['verdict']} {v.get('stage','')}")
            except Exception as e: res.append(f'{label}: {type(e).__name__} {str(e)[:120]}')
        n+=1; print(k,'| field',path,'offset',off,'|',' | '.join(res),flush=True)
