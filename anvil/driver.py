# SPDX-License-Identifier: GPL-2.0-only
"""Generate the C program that calls one function on a file of input vectors
and prints one line per call: return value, every byte the call was allowed
to write, and whether it wrote anywhere else.

The same source is built against the original C and against the Rust
candidate, so both sides decode inputs and report results identically. A call
that crashes or hangs costs one line ("!sig N"), not the run."""
from .contract import MAXCAP, MAXSTR, SLACK

PRELUDE = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <signal.h>
#include <unistd.h>
#include <sys/wait.h>
#include <sys/stat.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/prctl.h>
#include <fcntl.h>
static const uint8_t *blob; static size_t blen, pos;
static uint64_t take(int n){uint64_t v=0;for(int i=0;i<n;i++){uint64_t b=pos<blen?blob[pos]:0;pos++;v|=b<<(8*i);}return v;}
static uint64_t fnv(const uint8_t*p,size_t n){uint64_t h=1469598103934665603ull;for(size_t i=0;i<n;i++){h^=p[i];h*=1099511628211ull;}return h;}
#define GUARD 32
typedef struct{uint8_t*raw;uint8_t*base;size_t cap;int shared;uint64_t before;}buf_t;
static void balloc(buf_t*b,size_t cap){b->cap=cap;b->shared=0;
#ifdef SAN
  b->raw=malloc(cap?cap:1);b->base=cap?b->raw:b->raw+1;
#else
  b->raw=malloc(cap+2*GUARD);memset(b->raw,0xC3,cap+2*GUARD);b->base=b->raw+GUARD;
#endif
}
static int guard_bad(const buf_t*b){
#ifdef SAN
  (void)b;return 0;
#else
  if(b->shared)return 0;for(int i=0;i<GUARD;i++)if(b->raw[i]!=0xC3||b->base[b->cap+i]!=0xC3)return 1;return 0;
#endif
}
static void show(FILE*o,const uint8_t*p,size_t n){size_t m=n<96?n:96;fputc('"',o);for(size_t i=0;i<m;i++){uint8_t c=p[i];
  if(c>=32&&c<127&&c!='"'&&c!='\\')fputc(c,o);else fprintf(o,"\\x%02x",c);}fputc('"',o);if(n>m)fprintf(o,"...(%zu bytes)",n);}
'''

MAIN = r'''
static int out_fd=-1;
static void on_sig(int s,siginfo_t*si,void*uc){(void)uc;char m[16];int n=0;
  /* BUG() is the two-byte instruction ud2. Any other illegal instruction (stac, clac, a privileged or unknown opcode)
     means the function cannot run honestly in a process, which is a different verdict. */
  if(s==SIGILL&&si&&si->si_addr&&((const uint8_t*)si->si_addr)[0]==0x0f&&((const uint8_t*)si->si_addr)[1]==0x0b){m[n++]='!';m[n++]='b';m[n++]='u';m[n++]='g';m[n++]='\n';}
  else{m[n++]='!';m[n++]='s';m[n++]='i';m[n++]='g';m[n++]=' ';if(s>=10)m[n++]='0'+s/10;m[n++]='0'+s%10;m[n++]='\n';}
  if(out_fd>=0){ssize_t r=write(out_fd,m,n);(void)r;}_exit(s==SIGALRM?98:99);}
int main(int argc,char**argv){
  if(argc<3)return 2;
  /* a crashing candidate is an expected event: no core dumps, no crash reporter */
  struct rlimit z={0,0};setrlimit(RLIMIT_CORE,&z);prctl(PR_SET_DUMPABLE,0);
  FILE*f=fopen(argv[1],"rb");if(!f)return 2;
  uint32_t n=0;if(fread(&n,4,1,f)!=1)return 2;
  uint8_t**v=calloc(n?n:1,sizeof*v);uint32_t*l=calloc(n?n:1,4);
  for(uint32_t i=0;i<n;i++){if(fread(&l[i],4,1,f)!=1)return 2;v[i]=malloc(l[i]?l[i]:1);if(l[i]&&fread(v[i],1,l[i],f)!=l[i])return 2;}
  fclose(f);
  if(argc>3){long i=atol(argv[3]);if(i<0||(uint32_t)i>=n)return 2;alarm(2);run_one(v[i],l[i],stdout,1);return 0;}
  remove(argv[2]);
  volatile uint32_t*progress=mmap(0,4096,PROT_READ|PROT_WRITE,MAP_SHARED|MAP_ANONYMOUS,-1,0);if(progress==MAP_FAILED)return 3;
  uint32_t start=0;int strikes=0,hangs=0;
  while(start<n){
    fflush(0);pid_t pid=fork();
    if(pid<0)return 3;
    if(!pid){FILE*o=fopen(argv[2],"a");if(!o)_exit(3);out_fd=fileno(o);
      static char alt[1<<16];stack_t ss={.ss_sp=alt,.ss_size=sizeof alt};sigaltstack(&ss,0);
      struct sigaction sa;memset(&sa,0,sizeof sa);sa.sa_sigaction=on_sig;sa.sa_flags=SA_ONSTACK|SA_SIGINFO;
      int sigs[]={SIGILL,SIGSEGV,SIGBUS,SIGFPE,SIGABRT,SIGALRM,SIGTRAP};for(unsigned k=0;k<sizeof sigs/sizeof*sigs;k++)sigaction(sigs[k],&sa,0);
      for(uint32_t i=start;i<n;i++){*progress=i;alarm(1);run_one(v[i],l[i],o,0);fflush(o);}
      fclose(o);_exit(0);}
    int st=0;waitpid(pid,&st,0);
    if(WIFEXITED(st)&&WEXITSTATUS(st)==0)break;
    int handled=WIFEXITED(st)&&(WEXITSTATUS(st)==99||WEXITSTATUS(st)==98);
    if(!handled){FILE*o=fopen(argv[2],"a");if(!o)return 3;
      if(WIFSIGNALED(st))fprintf(o,"!sig %d\n",WTERMSIG(st));else fprintf(o,"!exit %d\n",WEXITSTATUS(st));fclose(o);}
    start=*progress+1;
    /* twenty hangs in a row: stop spending two seconds per input on a function that never returns */
    if(WIFEXITED(st)&&WEXITSTATUS(st)==98){strikes++;hangs++;}else strikes=0;
    if(strikes>=5||hangs>=12){FILE*o=fopen(argv[2],"a");if(!o)return 3;for(uint32_t i=start;i<n;i++)fprintf(o,"!sig 14\n");fclose(o);break;}
  }
  return 0;
}
'''


def ctype(p):
    if p.get('bool'):
        return '_Bool'
    return ('int' if p['signed'] else 'uint') + str(p['bits']) + '_t'


def generate(c, symbol):
    """C source of the driver for contract c calling `symbol`. `symbol` is a pointer-to-function object."""
    ps = c['params']
    r = c['ret']
    rt = 'void' if r['kind'] == 'void' else 'void*' if r['kind'] == 'ptr' else '_Bool' if r['kind'] == 'bool' else ('int' if r['signed'] else 'uint') + str(r['bits']) + '_t'
    proto = ', '.join('void*' if p['role'] == 'buf' else ctype(p) for p in ps) or 'void'
    L = [PRELUDE, f'typedef {rt} target_fn({proto});', f'extern target_fn *const {symbol};',
         'static void run_one(const uint8_t*b,size_t n,FILE*o,int verbose){', '  blob=b;blen=n;pos=0;char line[4096];int w=0;']
    ints = [i for i, p in enumerate(ps) if p['role'] == 'int']
    bufs = [i for i, p in enumerate(ps) if p['role'] == 'buf']
    for i in ints:
        p = ps[i]
        L.append(f'  uint64_t i{i}=take(8);')
        if p['governs']:
            L.append(f'  i{i}%={MAXCAP + 1};')
        elif p.get('bool'):
            L.append(f'  i{i}&=1;')
    for i in bufs:
        p = ps[i]
        L.append(f'  buf_t b{i};uint8_t alias{i}=take(1);uint64_t own{i}=take(2);(void)alias{i};(void)own{i};')
        ln = p['len']
        if ln == 'cstr':
            L += [f'  {{size_t len=own{i}%{MAXSTR + 1};size_t cap=len+1+{0 if p["const"] else SLACK};balloc(&b{i},cap);',
                  f'   for(size_t k=0;k<len;k++){{uint8_t ch=take(1);b{i}.base[k]=ch?ch:1;}}b{i}.base[len]=0;',
                  f'   for(size_t k=len+1;k<cap;k++)b{i}.base[k]=0xA5;}}']
        else:
            size = f'(size_t)i{ln["by"]}*{p["elem"]}' if 'by' in ln else str(ln['fixed'] * p['elem'])
            L += [f'  {{size_t cap={size};balloc(&b{i},cap);for(size_t k=0;k<cap;k++)b{i}.base[k]=take(1);}}']
    # Now and then two read-only buffers of the same shape are the very same memory.
    for n, i in enumerate(bufs):
        for j in bufs[:n]:
            a, b = ps[i], ps[j]
            if a['const'] and b['const'] and a['len'] == b['len'] and a['elem'] == b['elem']:
                L.append(f'  if(alias{i}%16==1&&!b{i}.shared&&!b{j}.shared){{free(b{i}.raw);b{i}=b{j};b{i}.shared=1;}}')
                break
    for i in bufs:
        L.append(f'  b{i}.before=fnv(b{i}.base,b{i}.cap);')
    L.append('  if(verbose){fprintf(o,"args:");')
    for i, p in enumerate(ps):
        if p['role'] == 'int':
            fmt = f'(long long)({ctype(p)})i{i}' if p['signed'] else f'(unsigned long long)({ctype(p)})i{i}'
            L.append(f'    fprintf(o," {p["name"]}={"%lld" if p["signed"] else "%llu"}",{fmt});')
        else:
            n = f'strlen((char*)b{i}.base)' if p['len'] == 'cstr' else f'b{i}.cap'
            L.append(f'    fprintf(o," {p["name"]}=");show(o,b{i}.base,{n});')
    L.append('    fprintf(o,"\\n");fflush(o);}')
    args = ', '.join(f'b{i}.base' if p['role'] == 'buf' else f'({ctype(p)})i{i}' for i, p in enumerate(ps))
    if r['kind'] == 'void':
        L.append(f'  {symbol}({args});w+=snprintf(line+w,sizeof line-w,"void");')
    elif r['kind'] == 'ptr':
        L.append(f'  uint8_t*r=(uint8_t*){symbol}({args});')
        L.append('  if(!r)w+=snprintf(line+w,sizeof line-w,"null");')
        for i in bufs:
            L.append(f'  else if(r>=b{i}.base&&r<=b{i}.base+b{i}.cap)w+=snprintf(line+w,sizeof line-w,"p{i}+%zu",(size_t)(r-b{i}.base));')
        L.append('  else w+=snprintf(line+w,sizeof line-w,"outside");')
    else:
        cast = '(uint8_t)' if r['kind'] == 'bool' else f'(uint{r["bits"]}_t)'
        L.append(f'  w+=snprintf(line+w,sizeof line-w,"%llx",(unsigned long long){cast}{symbol}({args}));')
    for i in bufs:
        p = ps[i]
        if p['const']:
            L.append(f'  if(fnv(b{i}.base,b{i}.cap)!=b{i}.before)w+=snprintf(line+w,sizeof line-w," !const-written:{p["name"]}");')
        else:
            L.append(f'  w+=snprintf(line+w,sizeof line-w," {p["name"]}=%016llx",(unsigned long long)fnv(b{i}.base,b{i}.cap));')
        L.append(f'  if(guard_bad(&b{i}))w+=snprintf(line+w,sizeof line-w," !wrote-outside:{p["name"]}");')
    L.append('  line[w++]=\'\\n\';fwrite(line,1,w,o);')
    L.append('  if(verbose){')
    for i in bufs:
        p = ps[i]
        if not p['const']:
            n = f'strnlen((char*)b{i}.base,b{i}.cap)' if p['len'] == 'cstr' else f'b{i}.cap'
            L.append(f'    fprintf(o,"after: {p["name"]}=");show(o,b{i}.base,{n});fprintf(o,"\\n");')
    L.append('  }')
    for i in bufs:
        L.append(f'  if(!b{i}.shared)free(b{i}.raw);')
    L.append('}')
    L.append(MAIN)
    return '\n'.join(L)
