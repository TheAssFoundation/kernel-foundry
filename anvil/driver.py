# SPDX-License-Identifier: GPL-2.0-only
"""Generate the C program that calls one function on a file of input vectors
and prints one line per call: return value, every byte the call was allowed
to write, and whether it wrote anywhere else.

The same source is built against the original C and against the Rust
candidate, so both sides decode inputs and report results identically. A call
that crashes or hangs costs one line ("!sig N"), not the run."""
from .contract import MAXCAP, MAXSTR, SLACK, MAX_NODES

PRELUDE = r'''
#define _GNU_SOURCE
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
static uint64_t rd_s;static unsigned rd_k;      /* the stand-in for RDSEED/RDRAND (below): one row of numbers per input */
static uint64_t fnv(const uint8_t*p,size_t n){uint64_t h=1469598103934665603ull;for(size_t i=0;i<n;i++){h^=p[i];h*=1099511628211ull;}return h;}
#define GUARD 4096
/* A long answer keeps its first FOLD bytes; the rest becomes one hash, so that nothing goes uncompared. Marks (" !...") stay
   readable, others look for them. Lines up to FOLD bytes are as they always were. */
#define LINE 131072
#define FOLD 3700
static uint64_t fnv(const uint8_t*p,size_t n);
static int fold(char*l,int w){if(w<=FOLD)return w;static char m[LINE];int k=0;
  for(int i=FOLD;i<w;i++)if(l[i]==' '&&i+1<w&&l[i+1]=='!'){int j=i+1;while(j<w&&l[j]!=' ')j++;if(k+j-i<1000){memcpy(m+k,l+i,j-i);k+=j-i;}i=j-1;}
  uint64_t h=fnv((uint8_t*)l+FOLD,w-FOLD);int at=FOLD+snprintf(l+FOLD,64," rest=%016llx",(unsigned long long)h);memcpy(l+at,m,k);return at+k;}
typedef struct{uint8_t*raw;uint8_t*base;size_t cap;int shared;uint64_t before;}buf_t;
#ifdef SAN
#define bfree free
#else
/* The plain build keeps every object in an area of its own, far from the heap and the libraries: 8 MiB of memory with 2 GiB
   of nothing on either side. The sanitizer cannot look into inline assembly, and `bt` with a register operand reaches
   memory up to 256 MiB from its base: with malloc such a call read whatever lay there and answered differently on every
   run. Here it hits a guard (seen afterwards), or nothing (it faults), the same way every time. */
#define AREA ((uint8_t*)0x100000000000ull)
#define SIDE 0x80000000ull
#define ROOM 0x800000ull
static size_t area_at;static int area_ok;
static uint8_t*area(size_t n){
  if(!area_ok){if(mmap(AREA,2*SIDE+ROOM,PROT_NONE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_NORESERVE|MAP_FIXED_NOREPLACE,-1,0)!=(void*)AREA)_exit(97);
    if(mprotect(AREA+SIDE,ROOM,PROT_READ|PROT_WRITE))_exit(97);area_ok=1;}
  n=(n+15)&~(size_t)15;if(area_at+n>ROOM)_exit(97);uint8_t*p=AREA+SIDE+area_at;area_at+=n;return p;}
static void bfree(void*p){(void)p;}
#endif
/* `shift` bytes (0..7) past a 16-byte boundary */
static void balloc_at(buf_t*b,size_t cap,int shift){b->cap=cap;b->shared=0;
#ifdef SAN
  b->raw=malloc(cap+shift+(cap?0:1));b->base=b->raw+shift+(cap?0:1);
#else
  b->raw=area(cap+2*GUARD+shift);memset(b->raw,0xC3,cap+2*GUARD+shift);b->base=b->raw+GUARD+shift;
#endif
}
static void balloc(buf_t*b,size_t cap){balloc_at(b,cap,0);}
static int guard_bad(const buf_t*b){
#ifdef SAN
  (void)b;return 0;
#else
  if(b->shared)return 0;for(int i=0;i<GUARD;i++)if(b->base[-1-i]!=0xC3||b->base[b->cap+i]!=0xC3)return 1;return 0;
#endif
}
/* regions a pointer may legitimately point into: argument buffers, records and the objects hung off them */
#define NREG 96
static const uint8_t*rg_b[NREG];static size_t rg_n[NREG];static const char*rg_nm[NREG];static int rg_c;
static void reg(const uint8_t*b,size_t n,const char*nm){if(rg_c<NREG){rg_b[rg_c]=b;rg_n[rg_c]=n;rg_nm[rg_c]=nm;rg_c++;}}
static int where(char*o,size_t m,const uint8_t*p,int*outside){if(!p)return snprintf(o,m,"null");
  for(int i=0;i<rg_c;i++)if(p>=rg_b[i]&&p<=rg_b[i]+rg_n[i])return snprintf(o,m,"%s+%zu",rg_nm[i],(size_t)(p-rg_b[i]));
  if(outside)*outside=1;return snprintf(o,m,"outside");}
static uint64_t fnv2(uint64_t h,const uint8_t*p,size_t n){for(size_t i=0;i<n;i++){h^=p[i];h*=1099511628211ull;}return h;}
static const uint8_t*slot(const uint8_t*b,size_t off){const uint8_t*v;memcpy(&v,b+off,8);return v;}
static void setp(uint8_t*b,size_t off,const uint8_t*v){memcpy(b+off,&v,8);}
static unsigned long long leaf(const uint8_t*b,size_t off,int n){unsigned long long v=0;memcpy(&v,b+off,n);return v;}
static void show(FILE*o,const uint8_t*p,size_t n){size_t m=n<96?n:96;fputc('"',o);for(size_t i=0;i<m;i++){uint8_t c=p[i];
  if(c>=32&&c<127&&c!='"'&&c!='\\')fputc(c,o);else fprintf(o,"\\x%02x",c);}fputc('"',o);if(n>m)fprintf(o,"...(%zu bytes)",n);}
'''

# RDSEED and RDRAND, rewritten at link time to an instruction that faults (oracle.standin). The answer is a number made
# from the input's bytes and the count of such instructions so far in this call, so the C and the Rust get the same one.
# One answer in four says "no number yet" (carry clear, register 0), as the processor may: the retry loops are walked too.
RD = r'''
#include <ucontext.h>
static uint64_t rd_next(void){if(!rd_k)rd_s=fnv(blob,blen);rd_k++;uint64_t z=(rd_s+=0x9E3779B97F4A7C15ull);z=(z^(z>>30))*0xBF58476D1CE4E5B9ull;z=(z^(z>>27))*0x94D049BB133111EBull;return z^(z>>31);}
static int rd_put(void*uc,uint64_t v){ucontext_t*u=uc;uint8_t*p=(uint8_t*)u->uc_mcontext.gregs[REG_RIP];int o16=0,rex=0;
  if(*p==0x66){o16=1;p++;}if((*p&0xF0)==0x40)rex=*p++;if(p[0]!=0x0f||p[1]!=0xb9||(p[2]&0xF0)!=0xF0)return 0;
  static const int m[16]={REG_RAX,REG_RCX,REG_RDX,REG_RBX,REG_RSP,REG_RBP,REG_RSI,REG_RDI,REG_R8,REG_R9,REG_R10,REG_R11,REG_R12,REG_R13,REG_R14,REG_R15};
  uint64_t*g=(uint64_t*)&u->uc_mcontext.gregs[m[(p[2]&7)|((rex&1)<<3)]];int ok=((v>>56)&3)!=1;if(!ok)v=0;
  if(rex&8)*g=v;else if(o16)*g=(*g&~0xffffull)|(v&0xffff);else *g=v&0xffffffffull;
  u->uc_mcontext.gregs[REG_EFL]=(u->uc_mcontext.gregs[REG_EFL]&~0x8d5ll)|ok;u->uc_mcontext.gregs[REG_RIP]=(greg_t)(p+3);return 1;}
/* LSL with a register as its source (the vDSO reads the number of the processor it runs on from a segment's limit; it
   changes whenever the scheduler moves the test): rewritten at link time to ud0 with the same register byte (0f ff /r),
   answered from the input like the others, zero flag set as on success (0.7.0, the owner's handoff of 31 Dec 2026, point 2). */
static int lsl_is(void*uc){ucontext_t*u=uc;const uint8_t*p=(const uint8_t*)u->uc_mcontext.gregs[REG_RIP];if(*p==0x66)p++;if((*p&0xF0)==0x40)p++;return p[0]==0x0f&&p[1]==0xff&&(p[2]&0xC0)==0xC0;}
static int lsl_put(void*uc,uint64_t v){ucontext_t*u=uc;uint8_t*p=(uint8_t*)u->uc_mcontext.gregs[REG_RIP];int o16=0,rex=0;
  if(*p==0x66){o16=1;p++;}if((*p&0xF0)==0x40)rex=*p++;
  static const int m[16]={REG_RAX,REG_RCX,REG_RDX,REG_RBX,REG_RSP,REG_RBP,REG_RSI,REG_RDI,REG_R8,REG_R9,REG_R10,REG_R11,REG_R12,REG_R13,REG_R14,REG_R15};
  uint64_t*g=(uint64_t*)&u->uc_mcontext.gregs[m[((p[2]>>3)&7)|((rex&4)<<1)]];v&=0xfffff;
  if(o16)*g=(*g&~0xffffull)|(v&0xffff);else *g=v;
  u->uc_mcontext.gregs[REG_EFL]|=0x40;u->uc_mcontext.gregs[REG_RIP]=(greg_t)(p+3);return 1;}
/* PUSHF: the processor's flags register, pushed on the stack (local_irq_save and its family). The arithmetic bits in it
   are whatever the last comparison left, and that one compared addresses: another value on every run, and another in
   the Rust (0x206 against 0x202 in `prb_reserve_in_last`). Rewritten at link time to the one-byte int1 (f1), which a
   process gets as SIGTRAP after the instruction; the handler pushes bit 1 (always set) and the interrupt flag, which
   comes from the input, so both ways of `irqs_disabled_flags()` are walked (0.7.0). */
static int em_sig;
static int pf_is(void*uc){ucontext_t*u=uc;const uint8_t*p=(const uint8_t*)u->uc_mcontext.gregs[REG_RIP];return em_sig==SIGTRAP&&p[-1]==0xf1;}
static int pf_put(void*uc,uint64_t v){ucontext_t*u=uc;uint64_t sp=(uint64_t)u->uc_mcontext.gregs[REG_RSP]-8,f=2|(v&0x200);
  memcpy((void*)sp,&f,8);u->uc_mcontext.gregs[REG_RSP]=(greg_t)sp;return 1;}
static int rd_is(void*uc){ucontext_t*u=uc;const uint8_t*p=(const uint8_t*)u->uc_mcontext.gregs[REG_RIP];if(*p==0x66)p++;if((*p&0xF0)==0x40)p++;return p[0]==0x0f&&p[1]==0xb9&&(p[2]&0xF0)==0xF0;}
'''

FUZZ_MAIN = r'''
/* The same calls under libFuzzer (`-DFUZZ`, see fuzz.py): only to find inputs that reach new code in the C. A crash or a
   hang is not a finding here, the next input simply follows; what an input is worth is decided afterwards by the
   ordinary plain and sanitized runs. */
#include <setjmp.h>
#include <sys/time.h>
static sigjmp_buf back;static FILE*nul;static char alt[1<<16];
static void on_fz(int s){(void)s;siglongjmp(back,1);}
int LLVMFuzzerInitialize(int*c,char***v){(void)c;(void)v;nul=fopen("/dev/null","w");
  stack_t ss={.ss_sp=alt,.ss_size=sizeof alt};sigaltstack(&ss,0);
  struct sigaction sa;memset(&sa,0,sizeof sa);sa.sa_handler=on_fz;sa.sa_flags=SA_ONSTACK;
  int sigs[]={SIGILL,SIGSEGV,SIGBUS,SIGFPE,SIGABRT,SIGVTALRM,SIGTRAP};for(unsigned k=0;k<sizeof sigs/sizeof*sigs;k++)sigaction(sigs[k],&sa,0);return 0;}
int LLVMFuzzerTestOneInput(const uint8_t*d,size_t n){
  struct itimerval t={{0,0},{0,100000}},off={{0,0},{0,0}};
  if(!sigsetjmp(back,1)){setitimer(ITIMER_VIRTUAL,&t,0);run_one(d,n,nul,0);}
  setitimer(ITIMER_VIRTUAL,&off,0);return 0;}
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
    /* The crash line is written by the child through a file number it keeps in its own memory. A function that writes
       wildly can overwrite that number (seen 31 Dec: cpuhp_store_callbacks, unwind_deferred_cancel: one answer short,
       the same input every time, so the function was put back in line for ever as a passing hiccup). The parent counts:
       an input that ended its child without leaving a line gets one here, and is struck like any other crash. */
    {FILE*c=fopen(argv[2],"r");uint32_t ln=0;if(c){int ch;while((ch=fgetc(c))!=EOF)if(ch=='\n')ln++;fclose(c);}
     if(ln<*progress+1){FILE*o=fopen(argv[2],"a");if(!o)return 3;for(;ln<*progress+1;ln++)fprintf(o,"!sig 0\n");fclose(o);}}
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


def _show_rec(i, p, o):
    """Verbose text for one record: its first scalar fields by name and where each pointer field points."""
    L = [f'    fprintf({o}," {p["name"]}={{");']
    shown = 0
    for l in p['leaves']:
        if shown >= 24:
            break
        if l['kind'] == 'int':
            n = l['bits'] // 8
            if l['signed']:
                L.append(f'    fprintf({o},"{l["path"]}=%lld ",(long long)(int{l["bits"]}_t)leaf(b{i}.base,{l["off"]},{n}));')
            else:
                L.append(f'    fprintf({o},"{l["path"]}=%llu ",leaf(b{i}.base,{l["off"]},{n}));')
            shown += 1
        elif l['kind'] == 'bits' and l['width'] <= 56:
            a = l['bit'] // 8
            n = (l['bit'] + l['width'] + 7) // 8 - a
            L.append(f'    fprintf({o},"{l["path"]}=%llu ",(leaf(b{i}.base,{a},{n})>>{l["bit"] - a * 8})&{(1 << l["width"]) - 1}ull);')
            shown += 1
        elif l['kind'] == 'raw' and l['path']:
            L.append(f'    fprintf({o},"{l["path"]}=");show({o},b{i}.base+{l["off"]},{min(l["size"], 32)});fputc(\' \',{o});')
            shown += 1
    for s in p['ptrs'][:12]:
        L.append(f'    {{char t[64];where(t,sizeof t,slot(b{i}.base,{s["off"]}),0);fprintf({o},"{s["path"]}->%s ",t);}}')
    L.append(f'    fprintf({o},"}}");')
    return L


def generate(c, symbol):
    """C source of the driver for contract c calling `symbol`. `symbol` is a pointer-to-function object."""
    ps = c['params']
    r = c['ret']
    rt = 'void' if r['kind'] == 'void' else 'void*' if r['kind'] == 'ptr' else '_Bool' if r['kind'] == 'bool' else ('int' if r['signed'] else 'uint') + str(r['bits']) + '_t'
    proto = ', '.join('void*' if p['role'] in ('buf', 'rec') else ctype(p) for p in ps) or 'void'
    L = [PRELUDE, f'typedef {rt} target_fn({proto});', f'extern target_fn *const {symbol};',
         'static void run_one(const uint8_t*b,size_t n,FILE*o,int verbose){', '  blob=b;blen=n;pos=0;rd_k=0;static char line[LINE];int w=0;', '#ifndef SAN', '  area_at=0;', '#endif']
    ints = [i for i, p in enumerate(ps) if p['role'] == 'int']
    bufs = [i for i, p in enumerate(ps) if p['role'] == 'buf']
    recs = [i for i, p in enumerate(ps) if p['role'] == 'rec']
    slots = [(i, n) for i in recs for n in range(len(ps[i]['ptrs']))]
    if recs:
        L.append('  rg_c=0;')
        # An input may end in one byte per pointer slot and "MIX!": 1 = NULL here, 2 = back to this record, 3 = the object
        # has a second one of its kind behind its first pointer. Without that ending every slot is as the contract says.
        L.append(f'  static const uint8_t none[{max(1, len(slots))}];const uint8_t*mix=none;'
                 f'if(blen>={len(slots) + 4}&&!memcmp(blob+blen-4,"MIX!",4)){{blen-={len(slots) + 4};mix=blob+blen;}}(void)mix;')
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
        # Half of the inputs keep malloc's alignment; the others start at every multiple of the element size below 8.
        # An oracle stored before contracts had `shift` gets the driver it was made with.
        new = f'balloc_at(&b{i},cap,alias{i}>=128?0:(alias{i}>>4)/{p["shift"]}*{p["shift"]});' if p.get('shift') else f'balloc(&b{i},cap);'
        if ln == 'cstr':
            L += [f'  {{size_t len=own{i}%{MAXSTR + 1};size_t cap=len+1+{0 if p["const"] else SLACK};' + new,
                  f'   for(size_t k=0;k<len;k++){{uint8_t ch=take(1);b{i}.base[k]=ch?ch:1;}}b{i}.base[len]=0;',
                  f'   for(size_t k=len+1;k<cap;k++)b{i}.base[k]=0xA5;}}']
        else:
            size = f'(size_t)i{ln["by"]}*{p["elem"]}' if 'by' in ln else str(ln['fixed'] * p['elem'])
            L += [f'  {{size_t cap={size};' + new + f'for(size_t k=0;k<cap;k++)b{i}.base[k]=take(1);}}']
    kids = []     # (record index, slot, variable)
    for i in recs:
        p = ps[i]
        L.append(f'  buf_t b{i};uint8_t alias{i}=take(1);uint64_t own{i}=take(2);(void)alias{i};(void)own{i};')
        L.append(f'  balloc(&b{i},{p["size"]});for(size_t k=0;k<{p["size"]};k++)b{i}.base[k]=take(1);reg(b{i}.base,{p["size"]},"p{i}");')
        for n, s in enumerate(p['ptrs']):
            if s['mode'] == 'kid':
                k, v = s['kid'], f'k{i}_{n}'
                L.append(f'  buf_t {v};uint64_t o{v}=take(2);(void)o{v};balloc(&{v},{k["size"]});for(size_t k=0;k<{k["size"]};k++){v}.base[k]=take(1);reg({v}.base,{k["size"]},"{v}");')
                if k['kind'] == 'str':
                    L.append(f'  for(size_t k=0;k<{k["size"]};k++)if(!{v}.base[k])${v}.base[k]=1;{v}.base[o{v}%{k["size"]}]=0;{v}.base[{k["size"] - 1}]=0;'.replace('$', ''))
                for off, at in k.get('selfs', []):
                    L.append(f'  setp({v}.base,{off},{v}.base+{at});')
                for off in k.get('nulls', []):
                    L.append(f'  setp({v}.base,{off},0);')
                kids.append((i, s, v))
        for n, off in enumerate(p.get('lists', [])):
            L.append(f'  uint8_t n{i}_{n}=take(1)%{MAX_NODES + 1};')
    for i in recs:      # pointer fields, once every record exists
        for n, s in enumerate(ps[i]['ptrs']):
            tgt = {'null': '0', 'self': f'b{i}.base+{s.get("at", 0)}', 'peer': f'b{s.get("peer", i)}.base+{s.get("at", 0)}', 'kid': f'k{i}_{n}.base'}[s['mode']]
            m = slots.index((i, n))
            L.append(f'  setp(b{i}.base,{s["off"]},mix[{m}]==1?0:mix[{m}]==2?b{i}.base:{tgt});')
            if s['mode'] == 'kid':
                k, v = s['kid'], f'k{i}_{n}'
                at = next(iter([*k.get('nulls', []), *[o for o, _ in k.get('selfs', [])]]), None)
                L.append(f'  buf_t c{v};int h{v}=0;')
                if at is not None:
                    L.append(f'  if(mix[{m}]==3){{h{v}=1;balloc(&c{v},{k["size"]});memcpy(c{v}.base,{v}.base,{k["size"]});reg(c{v}.base,{k["size"]},"{v}\'");setp({v}.base,{at},c{v}.base);}}')
        for n, off in enumerate(ps[i].get('lists', [])):      # a circular list: the head, then its entries in order
            v = f'l{i}_{n}'
            names = ','.join(f'"{v}.{k}"' for k in range(MAX_NODES))
            L.append(f'  buf_t {v}[{MAX_NODES}];{{static const char*const nm[]={{{names}}};uint8_t*at=b{i}.base+{off};'
                     f'for(int k=0;k<n{i}_{n};k++){{balloc(&{v}[k],16);uint8_t*e={v}[k].base;reg(e,16,nm[k]);setp(at,0,e);setp(e,8,at);at=e;}}'
                     f'setp(at,0,b{i}.base+{off});setp(b{i}.base,{off}+8,at);}}')
    for i, s, v in kids:
        L.append(f'  {v}.before=fnv({v}.base,{v}.cap);')
    for i in recs:
        L.append(f'  b{i}.before=fnv(b{i}.base,b{i}.cap);')
    if recs:
        for i in bufs:
            L.append(f'  reg(b{i}.base,b{i}.cap,"p{i}");')
    # Now and then two read-only buffers of the same shape are the very same memory.
    for n, i in enumerate(bufs):
        for j in bufs[:n]:
            a, b = ps[i], ps[j]
            if a['const'] and b['const'] and a['len'] == b['len'] and a['elem'] == b['elem']:
                L.append(f'  if(alias{i}%16==1&&!b{i}.shared&&!b{j}.shared){{bfree(b{i}.raw);b{i}=b{j};b{i}.shared=1;}}')
                break
    for i in bufs:
        L.append(f'  b{i}.before=fnv(b{i}.base,b{i}.cap);')
    L.append('  if(verbose){fprintf(o,"args:");')
    for i, p in enumerate(ps):
        if p['role'] == 'int':
            fmt = f'(long long)({ctype(p)})i{i}' if p['signed'] else f'(unsigned long long)({ctype(p)})i{i}'
            L.append(f'    fprintf(o," {p["name"]}={"%lld" if p["signed"] else "%llu"}",{fmt});')
        elif p['role'] == 'rec':
            L += _show_rec(i, p, 'o')
        else:
            n = f'strlen((char*)b{i}.base)' if p['len'] == 'cstr' else f'b{i}.cap'
            L.append(f'    fprintf(o," {p["name"]}=");show(o,b{i}.base,{n});')
    L.append('    fprintf(o,"\\n");fflush(o);}')
    args = ', '.join(f'b{i}.base' if p['role'] in ('buf', 'rec') else f'({ctype(p)})i{i}' for i, p in enumerate(ps))
    if r['kind'] == 'void':
        L.append(f'  {symbol}({args});w+=snprintf(line+w,sizeof line-w,"void");')
    elif r['kind'] == 'ptr':
        L.append(f'  uint8_t*r=(uint8_t*){symbol}({args});')
        L.append('  if(!r)w+=snprintf(line+w,sizeof line-w,"null");')
        for i in bufs:
            L.append(f'  else if(r>=b{i}.base&&r<=b{i}.base+b{i}.cap)w+=snprintf(line+w,sizeof line-w,"p{i}+%zu",(size_t)(r-b{i}.base));')
        if recs:
            L.append('  else w+=where(line+w,sizeof line-w,r,0);')
        else:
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
    if recs:
        L.append('  int po=0;')
    for i in recs:
        p = ps[i]
        if p['const']:
            L.append(f'  if(fnv(b{i}.base,b{i}.cap)!=b{i}.before)w+=snprintf(line+w,sizeof line-w," !const-written:{p["name"]}");')
        else:
            L.append('  {uint64_t h=1469598103934665603ull;' + ''.join(f'h=fnv2(h,b{i}.base+{a},{n});' for a, n in p['data']) +
                     f'w+=snprintf(line+w,sizeof line-w," {p["name"]}=%016llx",(unsigned long long)h);}}')
            for s in p['ptrs']:
                L.append(f'  if(w<LINE-600){{w+=snprintf(line+w,sizeof line-w," {p["name"]}.{s["path"]}>");w+=where(line+w,sizeof line-w,slot(b{i}.base,{s["off"]}),&po);}}')
        L.append(f'  if(guard_bad(&b{i}))w+=snprintf(line+w,sizeof line-w," !wrote-outside:{p["name"]}");')
    for i, s, v in kids:
        k = s['kid']
        L.append('  {uint64_t h=1469598103934665603ull;' + ''.join(f'h=fnv2(h,{v}.base+{a},{n});' for a, n in k['data']) +
                 f'if(w<LINE-600)w+=snprintf(line+w,sizeof line-w," {v}=%016llx",(unsigned long long)h);}}')
        for off, at in k.get('selfs', []):
            L.append(f'  if(w<LINE-600){{w+=snprintf(line+w,sizeof line-w," {v}@{off}>");w+=where(line+w,sizeof line-w,slot({v}.base,{off}),&po);}}')
        L.append(f'  if(guard_bad(&{v}))w+=snprintf(line+w,sizeof line-w," !wrote-outside:{ps[i]["name"]}.{s["path"]}");')
        slot = [*k.get('nulls', []), *[o for o, _ in k.get('selfs', [])]][:1]
        if slot:
            L.append(f'  if(h{v}){{uint64_t h=1469598103934665603ull;' + ''.join(f'h=fnv2(h,c{v}.base+{a},{n});' for a, n in k['data']) +
                     f'if(w<LINE-600){{w+=snprintf(line+w,sizeof line-w," {v}\'=%016llx>",(unsigned long long)h);w+=where(line+w,sizeof line-w,slot({v}.base,{slot[0]}),&po);'
                     f'w+=snprintf(line+w,sizeof line-w,">");w+=where(line+w,sizeof line-w,slot(c{v}.base,{slot[0]}),&po);}}'
                     f'if(guard_bad(&c{v}))w+=snprintf(line+w,sizeof line-w," !wrote-outside:{ps[i]["name"]}.{s["path"]}");bfree(c{v}.raw);}}')
    for i in recs:
        for n, off in enumerate(ps[i].get('lists', [])):
            v = f'l{i}_{n}'
            L.append(f'  for(int k=0;k<n{i}_{n};k++)if(w<LINE-600){{w+=snprintf(line+w,sizeof line-w," {v}.%d>",k);w+=where(line+w,sizeof line-w,slot({v}[k].base,0),&po);'
                     f'w+=snprintf(line+w,sizeof line-w,"<");w+=where(line+w,sizeof line-w,slot({v}[k].base,8),&po);'
                     f'if(guard_bad(&{v}[k]))w+=snprintf(line+w,sizeof line-w," !wrote-outside:{ps[i]["name"]}.list");}}')
    if recs:
        L.append('  if(po)w+=snprintf(line+w,sizeof line-w," !ptr-outside");')
    L.append(f'  if(w>=LINE-600)w+=snprintf(line+w,sizeof line-w," !line-full");')
    L.append('  w=fold(line,w);line[w++]=\'\\n\';fwrite(line,1,w,o);')
    L.append('  if(verbose){')
    for i in bufs:
        p = ps[i]
        if not p['const']:
            n = f'strnlen((char*)b{i}.base,b{i}.cap)' if p['len'] == 'cstr' else f'b{i}.cap'
            L.append(f'    fprintf(o,"after: {p["name"]}=");show(o,b{i}.base,{n});fprintf(o,"\\n");')
    for i in recs:
        if not ps[i]['const']:
            L.append(f'    fprintf(o,"after:");')
            L += _show_rec(i, ps[i], 'o')
            L.append('    fprintf(o,"\\n");')
        for n, off in enumerate(ps[i].get('lists', [])):
            v = f'l{i}_{n}'
            L.append(f'    for(int k=0;k<n{i}_{n};k++){{char t[64],u[64];where(t,sizeof t,slot({v}[k].base,0),0);where(u,sizeof u,slot({v}[k].base,8),0);'
                     f'fprintf(o,"after: entry {v}.%d next->%s prev->%s\\n",k,t,u);}}')
    L.append('  }')
    for i in bufs:
        L.append(f'  if(!b{i}.shared)bfree(b{i}.raw);')
    for i in recs:
        L.append(f'  bfree(b{i}.raw);')
    for i, s, v in kids:
        L.append(f'  bfree({v}.raw);')
    for i in recs:
        for n, off in enumerate(ps[i].get('lists', [])):
            L.append(f'  for(int k=0;k<n{i}_{n};k++)bfree(l{i}_{n}[k].raw);')
    L.append('}')
    guard = 'em_sig=s;if(s==SIGILL&&rd_is(uc)&&rd_put(uc,rd_next()))return;if(s==SIGILL&&lsl_is(uc)&&lsl_put(uc,rd_next()))return;if(pf_is(uc)&&pf_put(uc,rd_next()))return;'
    main = MAIN.replace('{(void)uc;char m[16];', '{' + guard + 'char m[16];')
    fuzz = FUZZ_MAIN.replace('static void on_fz(int s){(void)s;', 'static void on_fz(int s,siginfo_t*si,void*uc){(void)si;' + guard).replace(
        'sa.sa_handler=on_fz;sa.sa_flags=SA_ONSTACK;', 'sa.sa_sigaction=on_fz;sa.sa_flags=SA_ONSTACK|SA_SIGINFO;')
    if guard not in main or guard not in fuzz or 'sa.sa_sigaction=on_fz' not in fuzz:
        raise AssertionError('driver.py changed shape: the stand-in for RDSEED is not in the handlers')
    L.append(RD + '#ifdef FUZZ' + fuzz + '#else' + main + '#endif')
    return '\n'.join(L)
