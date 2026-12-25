"""Where does the C crash? crash.py KEY...: gdb backtraces of three inputs in the plain build."""
import sys,subprocess; sys.argv=[sys.argv[0],*sys.argv[1:]]; ks=sys.argv[1:]
exec(open('evidence/anvil-t3/gain.py').read().split("if __name__")[0]); O.run_driver=rd
def vote(cands,cl,live,rec,units,work,text,key,sym):
    if cl is None: raise Unsupported("alone")
    c=cands[-1]; (work/'d.c').write_text(O.generate(c,sym)); ok,u,e=O.link(units,cl.objects('plain'),[*O.linkflags(c),'-g',work/'d.c',work/'shim.c'],work/'d',work,'plain')
    vs=O.vectors.make(c,text,key)[0][:60]; (work/'v').write_bytes(O.vectors.pack(vs)); out=O.run_driver(work/'d',work/'v',work/'o',len(vs)); bad=[i for i,l in enumerate(out) if l.startswith('!sig')]
    print('=====',key,c['variant'],len(bad),'of',len(vs))
    for i in bad[:2]:
        r=subprocess.run(['gdb','-q','-batch','-ex','handle SIGSEGV stop nopass' if 0 else 'set confirm off','-ex',f'run {work}/v x {i}','-ex','bt 6','-ex','x/i $rip','-ex','info registers rax rcx rdi rsi rdx',str(work/'d')],capture_output=True,text=True,timeout=60); print('\n'.join(l[:230] for l in r.stdout.splitlines() if l.startswith(('#','=>','r')) ))
    raise Unsupported("looked")
O._vote=vote
for k in ks: print(one(k)[:2])
