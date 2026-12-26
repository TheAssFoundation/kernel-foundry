# SPDX-License-Identifier: GPL-2.0-only
"""Phase 5 spike, step "swap": in an unpacked kernel tree, take N self-contained global functions with integer arguments, rename the C
body to kc_NAME, let the Rust translation provide NAME, and add a probe that compares both inside the kernel. Usage: spike.py SRC CANDS.json N"""
import json,sys,re,struct,sqlite3,collections
from pathlib import Path
from compression import zstd
src,cands,N=Path(sys.argv[1]),json.load(open(sys.argv[2])),int(sys.argv[3]); A=Path('out/anvil')
rec={}
for l in zstd.decompress((A/'corpus/lab/census.jsonl.zst').read_bytes()).splitlines():
    r=json.loads(l); rec[r['key']]=r
db=sqlite3.connect(f'file:{A}/state/anvil.sqlite?mode=ro',uri=True)
def rust(k):
    h=json.loads(db.execute('select data from items where key=?',(k,)).fetchone()[0])['result']['rust']
    return zstd.decompress((A/'state/cas'/h[:2]/(h+'.zst')).read_bytes()).decode()
def oracle(k):
    h=json.loads(db.execute('select data from items where key=?',(k,)).fetchone()[0])['oracle']
    return json.loads(zstd.decompress((A/'state/cas'/h[:2]/(h+'.zst')).read_bytes()))
pick=[];why=collections.Counter()
for c in sorted(cands,key=lambda c:-(c.get('distinct') or 0)):
    if c['cls']!='global, self-contained': continue
    r=rec[c['key']]; f,n=c['key'].split('::')
    if any(p['kind'] not in('int','bool') or p['bits']>64 for p in r['params']) or r['ret']['kind'] not in('int','bool') or not r['params'] or len(r['params'])>6: why['not integers only']+=1; continue
    if c['panic'] or (c['distinct'] or 0)<2: why['can panic, or under 2 different outputs']+=1; continue
    t=(src/f).read_text().split('\n'); a,b=r['line']-1,r['end']-1
    if not re.search(rf'\b{n}\s*\(','\n'.join(t[a:b+1]).split('{')[0]) or t[b].rstrip()[-1:]!='}': why['defined through a macro']+=1; continue
    if re.search(r'__init\b|__head\b|__weak\b','\n'.join(t[a:b+1]).split('{')[0]): why['init, head or weak']+=1; continue
    pick.append((c['key'],f,n,a,b,r))
    if len(pick)==N: break
print(len(pick),'picked;',dict(why))
by=collections.defaultdict(list)
for p in pick: by[p[1]].append(p)
for f,ps in by.items():
    t=(src/f).read_text().split('\n')
    for _,_,n,a,b,_ in sorted(ps,key=lambda p:-p[3]):
        t[b]+=f'\n#undef {n}'; t[a]=f'#define {n} kc_{n}\n'+t[a]
    (src/f).write_text('\n'.join(t))
D=src/'lib/foundry'; D.mkdir()
mods=[];probe=[];blobs=[]
for i,(k,f,n,a,b,r) in enumerate(pick):
    s=re.sub(r'^\s*#!\[[^\]]*\]\s*$','',rust(k),flags=re.M)
    mods.append(f'/* {k} */\nmod f{i} {{\n{s}\n}}')
    ty=lambda t:'bool' if t['kind']=='bool' else ('s' if t['signed'] else 'u')+str(t['bits'])
    o=oracle(k); ip=o['contract']['params']; assert [p['role'] for p in ip]==['int']*len(ip) and len(ip)==len(r['params']),k
    rows=b'';m=0;mask=(1<<r['ret']['bits'])-1
    for vs,es in ((o['tune'],o['tune_expected']),(o['held'],o['held_expected'])):
        for v,e in zip(vs,es):
            e=e.split()[0] if e else '~'   # a world adds calls= and mem= after the answer
            if e=='~' or not re.fullmatch('[0-9a-f]+',e): continue
            v=bytes.fromhex(v);at=0;w=[]
            for p in ip:
                n_=1 if p.get('bool') else p['bits']//8; w.append(int.from_bytes(v[at:at+n_].ljust(n_,b'\0'),'little')); at+=8   # every integer is stored as 8 bytes
            rows+=struct.pack('<7Q',*(w+[0]*6)[:6],int(e,16)&mask);m+=1
    (D/f'v{i}.bin').write_bytes(rows); blobs.append(f'.globl kf_v{i}\nkf_v{i}: .incbin "{D}/v{i}.bin"')
    ps=', '.join(ty(p) for p in r['params']); args=', '.join(f'({ty(p)})v[{j}]' for j,p in enumerate(r['params']))
    probe.append((f'extern const u64 kf_v{i}[]; extern {ty(r["ret"])} r_{i}({ps}) __asm__("{n}"); extern {ty(r["ret"])} c_{i}({ps}) __asm__("kc_{n}");',
      f'\tbad = 0; for (i = 0; i < {m}; i++) {{ const u64 *v = kf_v{i} + 7 * i; u64 w = (u64)r_{i}({args}) & {hex(mask)}ull; if (w != v[6] || w != ((u64)c_{i}({args}) & {hex(mask)}ull)) bad++; }}\n\tpr_info("FOUNDRY: {n} %u/{m} same\\n", {m} - bad); total += bad; cases += {m}; cond_resched();'))
(D/'kf_vec.S').write_text('.section .rodata\n.balign 8\n'+'\n'.join(blobs)+'\n')
(D/'kf_rust.rs').write_text('// SPDX-License-Identifier: GPL-2.0\n#![no_std]\n#![allow(warnings, unused, non_snake_case, non_camel_case_types, non_upper_case_globals, unused_unsafe, unsafe_op_in_unsafe_fn, unreachable_pub, missing_docs, static_mut_refs)]\n#![allow(clippy::all)]\n'+'\n'.join(mods)+'\n')
(D/'kf_probe.c').write_text('''// SPDX-License-Identifier: GPL-2.0-only
#include <linux/types.h>
#include <linux/init.h>
#include <linux/printk.h>
#include <linux/sched.h>
#include <linux/reboot.h>
'''+'\n'.join(p[0] for p in probe)+'''
static int __init kf_probe(void)
{
	u32 i, bad, total = 0, cases = 0;
'''+'\n'.join(p[1] for p in probe)+f'''
	pr_info("FOUNDRY: functions={len(pick)} cases=%u differences=%u %s\\n", cases, total, total ? "FAIL" : "PASS");
	emergency_restart();
	return 0;
}}
late_initcall_sync(kf_probe);
''')
(D/'Makefile').write_text('obj-y += kf_rust.o kf_probe.o kf_vec.o\n')
m=src/'lib/Makefile'; m.write_text(m.read_text()+'\nobj-y += foundry/\n')
json.dump([p[0] for p in pick],open(src/'picked.json','w'),indent=0)
