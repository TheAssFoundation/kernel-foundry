# SPDX-License-Identifier: GPL-2.0-only
"""The C driver for a function with a world (world.py): the same program shape as driver.py, but objects, globals and stubs
come from tables. One line per input:

    <result> calls=<how many>:<hash of every call with its arguments and the memory at that moment> mem=<hash> <what changed>

A pointer never appears as an address, only as the object it points into, so the C and the Rust build can be compared."""
import json, re
from .contract import MAXCAP, MAXSTR, SLACK
from .driver import PRELUDE, MAIN, FUZZ_MAIN, RD, ctype
from . import world as W

RUNTIME = r'''
#include <ucontext.h>
#include <sys/syscall.h>
#ifndef PR_SET_TSC
#define PR_SET_TSC 26
#define PR_TSC_SIGSEGV 2
#endif
#undef NREG
typedef struct{uint32_t off;uint16_t n;uint8_t bit,width;const char*path;}hot_t;      /* width 0: n plain bytes */
typedef struct{uint32_t off;uint8_t to,choice;int32_t ref;const char*path;}ptr_t;      /* to: 1 this object, 2 node, 3 function */
typedef struct{uint32_t at,n;}run_t;
typedef struct{const char*name;uint32_t size;uint8_t kind,quiet;const hot_t*hot;uint16_t nh;const ptr_t*ptr;uint16_t np;const run_t*fill;uint16_t nf;void*sym;uint32_t lead,room;const char*before,*behind;}node_t;      /* lead, room: spare bytes before and behind the object, in its buffer (world.py, roomy) */
typedef struct{int node;uint32_t off,at;int a,b;}list_t;
extern const node_t N[];extern const int NN;extern const list_t LS[];extern const int NL;
extern char __executable_start[],_end[],_start[],etext[];
typedef struct{const uint8_t*b;size_t n;const char*nm;}zone_t;
static zone_t Z[512];static int zc;static const uint8_t*zlo,*zhi;static const uint8_t*stk;
static buf_t B[W_NODES];static uint8_t*was[W_NODES];
#define OB(i) (B[i].base+N[i].lead)      /* where object i begins in its buffer */
static void zone(const void*b,size_t n,const char*nm){if(zc>=512)_exit(97);Z[zc].b=b;Z[zc].n=n;Z[zc].nm=nm;zc++;if(!zlo||(const uint8_t*)b<zlo)zlo=b;if((const uint8_t*)b+n>zhi)zhi=(const uint8_t*)b+n;}
static int in_stack(const uint8_t*p){return p>stk-(1<<20)&&p<stk+(1<<16);}
static int in_image(const uint8_t*p){return p>=(uint8_t*)__executable_start&&p<=(uint8_t*)_end;}
/* zone index, or -1 not a pointer we know, -2 stack, -3 somewhere in the program, -4 its code: only a
   return address (_RET_IP_), as every function whose address the C takes has a zone. */
static int zfind(uint64_t v,size_t*off){const uint8_t*p=(const uint8_t*)v;if(v<65536)return -1;
  if(p>=zlo&&p<=zhi){for(int i=0;i<zc;i++)if(p>=Z[i].b&&p<Z[i].b+Z[i].n){*off=p-Z[i].b;return i;}
    for(int i=0;i<zc;i++)if(Z[i].n>1&&p==Z[i].b+Z[i].n){*off=Z[i].n;return i;}}
  if(in_stack(p))return -2;if(p>=(uint8_t*)_start&&p<(uint8_t*)etext&&v!=0x5a5a5a5a)return -4;     /* that number is the fill byte 0x5a, not an address */
  if(in_image(p))return -3;return -1;}
/* A pointer to a text constant means the text: `return "write-back";` is the same answer wherever the linker put it. */
__attribute__((no_sanitize("address"))) static int text(uint64_t v){const char*s=(const char*)v;int n=0;for(;n<64&&in_image((const uint8_t*)s+n)&&((s[n]>=32&&s[n]<127)||s[n]=='\n'||s[n]=='\t');n++);return n&&n<64&&!s[n]?n:0;}
/* ---- what happened ---- */
static char tr[1<<15];static size_t tn;static uint64_t th;static uint32_t events;static int lost,talk;
static void say(const char*f,...)__attribute__((format(printf,1,2)));
#include <stdarg.h>
static void say(const char*f,...){char t[512];va_list a;va_start(a,f);int n=vsnprintf(t,sizeof t,f,a);va_end(a);if(n>(int)sizeof t-1)n=sizeof t-1;
  th=fnv2(th,(uint8_t*)t,n);if(tn+n<sizeof tr){memcpy(tr+tn,t,n);tn+=n;}}
static void say_word(uint64_t v,int strict){size_t o=0;int z=zfind(v,&o);
  if(z>=0){if(o)say("%s+%zu",Z[z].nm,o);else say("%s",Z[z].nm);}
  else if(z==-4)say("(return address)");else if(z==-2){say("(local variable)");if(strict)lost=1;}else if(z==-3){if(text(v))say("\"%s\"",(char*)v);else{say("(static data)");lost=1;}}
  else if((int64_t)v<0&&(int64_t)v>=-4095)say("%lld",(long long)v);else if(!v)say("NULL");else say("%#llx",(unsigned long long)v);}
static uint64_t mix(uint64_t h,uint64_t v){h^=v;h*=0x9E3779B97F4A7C15ull;return h^(h>>29);}
static uint64_t canon(const uint8_t*b,size_t n,int strict){uint64_t h=1469598103934665603ull;size_t i=0;
  for(;i+8<=n;i+=8){uint64_t v;memcpy(&v,b+i,8);if(!v){h=mix(h,0);continue;}size_t o=0;int z=zfind(v,&o);
    if(z>=0)h=mix(mix(h,z+77),o);else if(z==-3&&text(v))h=mix(h,fnv((uint8_t*)v,text(v)));else if(z<-1){h=mix(h,-z);if(strict&&z!=-4)lost=1;}else h=mix(h,v);}
  for(;i<n;i++)h=mix(h,b[i]);return h;}
static int changed(int i){return B[i].cap&&memcmp(B[i].base,was[i],B[i].cap)!=0;}
static uint64_t memory(int strict){uint64_t h=7;for(int i=0;i<NN;i++)if(!N[i].quiet&&changed(i))h=mix(mix(h,i+1),canon(B[i].base,B[i].cap,strict));return h;}
static const char*field(const node_t*n,size_t off,char*t,size_t m){const char*best=0;size_t at=0;
  if(off<n->lead){snprintf(t,m,"%s",n->before);return t;}off-=n->lead;if(n->room&&off>=n->size){snprintf(t,m,"%s",n->behind);return t;}
  for(int k=0;k<n->nh;k++){size_t a=n->hot[k].off,e=a+(n->hot[k].width?(n->hot[k].bit+n->hot[k].width+7)/8:n->hot[k].n);if(off+8>a&&off<e&&(!best||a<=off)){best=n->hot[k].path;at=a;}}
  for(int k=0;k<n->np;k++)if(n->ptr[k].off==off){best=n->ptr[k].path;at=off;}
  if(best&&*best)snprintf(t,m,"%s.%s",n->name,best);else snprintf(t,m,"%s+%zu",n->name,off);(void)at;return t;}
/* the changed words of every object, for people and for the translator */
static void tell(FILE*o,const char*lead){int left=14;size_t s0=tn;uint64_t h0=th;int l0=lost;
  for(int i=0;i<NN&&left>0;i++)if(!N[i].quiet&&changed(i))for(size_t k=0;k<B[i].cap&&left>0;k+=8){size_t w=B[i].cap-k<8?B[i].cap-k:8;
    if(memcmp(B[i].base+k,was[i]+k,w)){uint64_t a=0,b=0;memcpy(&a,was[i]+k,w);memcpy(&b,B[i].base+k,w);char t[200];
      size_t m0=tn;say("%s offset %ld: ",field(&N[i],k,t,sizeof t),(long)k-(long)N[i].lead);say_word(a,0);say(" -> ");say_word(b,0);fprintf(o,"%s%.*s\n",lead,(int)(tn-m0),tr+m0);left--;}}
  if(!left)fprintf(o,"%s...\n",lead);tn=s0;th=h0;lost=l0;}
static FILE*vo;
static void ev_open(const char*nm){if(++events>20000)raise(W_HANG);say("%s(",nm);}
static void ev_close(void){say(")");if(events<=24)th=mix(th,memory(0));if(talk&&vo){fprintf(vo,"  call %u: %.*s\n",events,(int)(tn<sizeof tr-600?tn:0),tr);tell(vo,"      memory then: ");tn=0;}else say(" ");}
static void ev_int(int c,uint64_t v,int bits,int sg){if(c)say(", ");if(bits<64)v&=(1ull<<bits)-1;
  if(sg){int64_t x=bits<64?(int64_t)(v<<(64-bits))>>(64-bits):(int64_t)v;size_t o;if(zfind(v,&o)!=-1)say_word(v,0);else say("%lld",(long long)x);}
  else{size_t o;if(bits==64&&zfind(v,&o)!=-1)say_word(v,0);else say("%llu",(unsigned long long)v);}}
__attribute__((no_sanitize("address"))) static void ev_ptr(int c,const void*p,int text){if(c)say(", ");size_t o;int z=zfind((uint64_t)p,&o);
  if(text&&p&&(z==-3||z>=0)){size_t room=z>=0?Z[z].n-o:128;char t[72];size_t n=0;const char*s=p;while(n<64&&n<room&&s[n]){t[n]=s[n]>=32&&s[n]<127?s[n]:'?';n++;}t[n]=0;say("\"%s\"",t);return;}
  say_word((uint64_t)p,0);}
static int local(const void*p){size_t o;return zfind((uint64_t)p,&o)==-2;}
static void ev_loc(int c,const void*p,size_t off,int n){if(!local(p))return;uint64_t v=0;memcpy(&v,(const uint8_t*)p+off,n);say(c?", +%zu=":" {+%zu=",off);say_word(v,0);}
static void ev_end(const void*p){if(local(p))say("}");}
static void ev_raw(const void*p,uint64_t n){if(!local(p)||!n||n>64)return;say(" {");for(uint64_t i=0;i<n;i++)say("%02x",((const uint8_t*)p)[i]);say("}");}
static uint8_t tape[W_TAPE*8];static uint32_t tp;
static uint64_t next(void){uint64_t v;memcpy(&v,tape+8*(tp++%W_TAPE),8);return v;}
static uint64_t ans_int(int bits,int bl){uint64_t v=next();if(bl)return v&1;return bits<64?v&((1ull<<bits)-1):v;}
static void*ans_ptr(int a,int b,int err){uint64_t v=next();unsigned k=v>>56;if(a<0||k==0x7E)return 0;if(err&&k==0x7D)return (void*)(int64_t)-(int64_t)(1+(v>>8)%133);return OB(b>=0&&(tp&1)?b:a);}
static uint64_t fixup(uint64_t ip);
/* ---- instructions a process may not use: written down, answered from the input, stepped over ---- */
static uint64_t*rg(ucontext_t*u,int r){static const int m[16]={REG_RAX,REG_RCX,REG_RDX,REG_RBX,REG_RSP,REG_RBP,REG_RSI,REG_RDI,REG_R8,REG_R9,REG_R10,REG_R11,REG_R12,REG_R13,REG_R14,REG_R15};return (uint64_t*)&u->uc_mcontext.gregs[m[r&15]];}
static void ev_ins(const char*nm,int n,uint64_t a,uint64_t b){ev_open(nm);if(n>0)ev_int(0,a,64,0);if(n>1)ev_int(1,b,64,0);ev_close();}
static int emulate(void*uc){ucontext_t*u=uc;uint8_t*s=(uint8_t*)u->uc_mcontext.gregs[REG_RIP],*p=s;if(em_sig==SIGTRAP){if(!pf_is(uc)||!in_image(p-1))return 0;ev_ins("pushf",0,0,0);return pf_put(uc,next());}if(!in_image(p))return 0;if(rd_is(uc)){const uint8_t*q=s;if(*q==0x66)q++;if((*q&0xF0)==0x40)q++;ev_ins(q[2]&8?"rdseed":"rdrand",0,0,0);return rd_put(uc,next());}if(lsl_is(uc)){ev_ins("lsl",0,0,0);return lsl_put(uc,next());}uint64_t to=fixup((uint64_t)s);if(to){u->uc_mcontext.gregs[REG_RIP]=(greg_t)to;return 1;}int rex=0,o16=0;
  for(;;p++){if(*p==0x66)o16=1;else if(*p==0xF3||*p==0xF2||*p==0x2E||*p==0x3E);else break;}
  if((*p&0xF0)==0x40)rex=*p++;
  uint64_t*ax=rg(u,0),*cx=rg(u,1),*dx=rg(u,2);uint8_t c=*p++;int w=o16?16:32;
#define DONE do{u->uc_mcontext.gregs[REG_RIP]=(greg_t)p;return 1;}while(0)
#define PUT(r,v,bits) do{uint64_t m_=(bits)==32?0xffffffffull:((1ull<<(bits))-1);*(r)=((bits)==32?0:*(r)&~m_)|((v)&m_);}while(0)
  switch(c){case 0xFA:ev_ins("cli",0,0,0);DONE;case 0xFB:ev_ins("sti",0,0,0);DONE;case 0xF4:ev_ins("hlt",0,0,0);DONE;
    case 0xEC:ev_ins("inb",1,*dx&0xffff,0);PUT(ax,next(),8);DONE;case 0xED:ev_ins(o16?"inw":"inl",1,*dx&0xffff,0);PUT(ax,next(),w);DONE;
    case 0xEE:ev_ins("outb",2,*ax&0xff,*dx&0xffff);DONE;case 0xEF:ev_ins(o16?"outw":"outl",2,o16?*ax&0xffff:*ax&0xffffffff,*dx&0xffff);DONE;
    case 0xE4:{unsigned i=*p++;ev_ins("inb",1,i,0);PUT(ax,next(),8);DONE;}case 0xE5:{unsigned i=*p++;ev_ins(o16?"inw":"inl",1,i,0);PUT(ax,next(),w);DONE;}
    case 0xE6:{unsigned i=*p++;ev_ins("outb",2,*ax&0xff,i);DONE;}case 0xE7:{unsigned i=*p++;ev_ins(o16?"outw":"outl",2,o16?*ax&0xffff:*ax&0xffffffff,i);DONE;}
    case 0x0F:c=*p++;switch(c){
      case 0x30:ev_ins("wrmsr",2,*cx&0xffffffff,(*dx<<32)|(*ax&0xffffffff));DONE;
      case 0x32:case 0x33:ev_ins(c==0x32?"rdmsr":"rdpmc",1,*cx&0xffffffff,0);{uint64_t v=next();*ax=v&0xffffffff;*dx=v>>32;}DONE;
      case 0x31:ev_ins("rdtsc",0,0,0);{uint64_t v=next();*ax=v&0xffffffff;*dx=v>>32;}DONE;
      case 0xA2:ev_ins("cpuid",2,*ax&0xffffffff,*cx&0xffffffff);{uint64_t v=next(),x=next();*ax=v&0xffffffff;*rg(u,3)=v>>32;*cx=x&0xffffffff;*dx=x>>32;}DONE;
      case 0x06:ev_ins("clts",0,0,0);DONE;case 0x08:ev_ins("invd",0,0,0);DONE;case 0x09:ev_ins("wbinvd",0,0,0);DONE;
      case 0x20:case 0x21:{uint8_t m=*p++;char t[8];snprintf(t,8,"r%cr%d",c==0x20?'c':'d',((m>>3)&7)|((rex&4)<<1));t[0]='r';ev_ins(t,0,0,0);*rg(u,(m&7)|((rex&1)<<3))=next();DONE;}
      case 0x22:case 0x23:{uint8_t m=*p++;char t[8];snprintf(t,8,"w%cr%d",c==0x22?'c':'d',((m>>3)&7)|((rex&4)<<1));ev_ins(t,1,*rg(u,(m&7)|((rex&1)<<3)),0);DONE;}
      case 0x01:{uint8_t m=*p++;if(m==0xCA||m==0xCB)DONE;if(m==0xF8){ev_ins("swapgs",0,0,0);DONE;}
        if(m==0xF9){ev_ins("rdtscp",0,0,0);uint64_t v=next();*ax=v&0xffffffff;*dx=v>>32;*cx=0;DONE;}
        if(m==0xD1){ev_ins("xsetbv",2,*cx&0xffffffff,(*dx<<32)|(*ax&0xffffffff));DONE;}
        int mod=m>>6,r=(m>>3)&7,b=m&7;if(mod==3||(r!=7&&r!=2&&r!=3))return 0;uint64_t ea=0;
        if(b==4){uint8_t x=*p++;int ix=((x>>3)&7)|((rex&2)<<2),bs=x&7;if(bs==5&&mod==0){ea=(int64_t)*(int32_t*)p;p+=4;}else ea=*rg(u,bs|((rex&1)<<3));if(ix!=4)ea+=*rg(u,ix)<<(x>>6);}
        else if(b==5&&mod==0){ea=(uint64_t)(p+4)+(int64_t)*(int32_t*)p;p+=4;}else ea=*rg(u,b|((rex&1)<<3));
        if(mod==1)ea+=(int64_t)*(int8_t*)p++;else if(mod==2){ea+=(int64_t)*(int32_t*)p;p+=4;}
        ev_ins(r==7?"invlpg":r==2?"lgdt":"lidt",1,ea,0);DONE;}
    }}return 0;}
/* The time stamp counter and cpuid (which differs between cores) answer from the input too, but only for the kernel: the
   sanitizer reads the counter for itself. Without cpuid faulting in the processor its real answer stays. */
static void tsc(int on){prctl(PR_SET_TSC,on?1:PR_TSC_SIGSEGV,0,0,0);syscall(SYS_arch_prctl,0x1012,on);}
/* ---- one call ---- */
static const uint8_t*im;static size_t iml;      /* bytes recorded in a booted kernel, inside the input (real.py); 0 without */
static const uint8_t*gv;      /* the end piece of an input (vectors.py, GN): one byte for every object, then one for every parameter */
static void prepare_nodes(void){
  for(int i=0;i<NN;i++){const node_t*n=&N[i];
    if(n->sym){B[i].base=n->sym;B[i].raw=0;B[i].cap=n->size;B[i].shared=1;}else balloc(&B[i],(size_t)n->lead+n->size+n->room);
    zone(OB(i),n->size,n->name);if(n->lead)zone(B[i].base,n->lead,n->before);if(n->room)zone(OB(i)+n->size,n->room,n->behind);}
  for(int i=0;i<NN;i++){const node_t*n=&N[i];uint8_t*b=OB(i);memset(B[i].base,0,B[i].cap);uint8_t f=take(1);
    if(f)for(int k=0;k<n->nf;k++)memset(b+n->fill[k].at,f,n->fill[k].n);
    if(f&&(n->lead||n->room)){uint32_t s=f*2654435761u+(uint32_t)i*40503u+7;      /* the spare bytes: zero, or every one its own value, so that an offset there matters */
      uint8_t*x=B[i].base;for(uint32_t j=0;j<n->lead;j++){s=s*1103515245u+12345u;x[j]=(uint8_t)(s>>16);}
      x=b+n->size;for(uint32_t j=0;j<n->room;j++){s=s*1103515245u+12345u;x[j]=(uint8_t)(s>>16);}}
    if(gv[i]){uint32_t s=gv[i]*2654435761u+(uint32_t)i*40503u+1;int few=!(gv[i]&1);      /* bytes the contract does not name: each its own value */
      for(int k=0;k<n->nf;k++)for(uint32_t j=0;j<n->fill[k].n;j++){s=s*1103515245u+12345u;if(few&&((s>>24)&7))continue;b[n->fill[k].at+j]=(uint8_t)(s>>16);}}
    for(int k=0;k<n->nh;k++){const hot_t*h=&n->hot[k];
      if(!h->width){for(int j=0;j<h->n;j++)b[h->off+j]=take(1);continue;}
      uint64_t v=take(h->n),cur=0;int by=(h->bit+h->width+7)/8;if(by>8){continue;}memcpy(&cur,b+h->off,by);
      uint64_t m=(h->width==64?~0ull:((1ull<<h->width)-1))<<h->bit;cur=(cur&~m)|((v<<h->bit)&m);memcpy(b+h->off,&cur,by);}
    if(n->kind==1){size_t e=n->size-1;b[e]=0;}
    for(int k=0;k<n->np;k++){const ptr_t*q=&n->ptr[k];int c=q->choice?take(1):0;setp(b,q->off,c?0:q->to==1?b+q->ref:q->to==2?OB(q->ref):(const uint8_t*)FN[q->ref]);}}
  /* lists: 0 one entry, 1 none, 2 two */
  for(int i=0;i<NL;i++){int c=take(1);if(c==1)continue;const list_t*l=&LS[i];uint8_t*h=OB(l->node)+l->off,*at=h;
    for(int k=0;k<(c==2&&l->b>=0?2:1);k++){uint8_t*e=OB(k?l->b:l->a)+l->at;setp(at,0,e);setp(e,8,at);at=e;}setp(at,0,h);setp(h,8,at);}
  for(int i=0;i<W_TAPE*8;i++)tape[i]=take(1);tp=0;}
static void finish_nodes(void){for(int i=0;i<NN;i++){free(was[i]);was[i]=0;if(!B[i].shared)bfree(B[i].raw);}}
'''

# Only in a driver whose contract has stand-ins with a rule (`+facts`): does this input ask them to answer anything?
WILD = 'static int wild_(void){unsigned h=7;for(int i=0;i<W_TAPE*8;i++)h=h*31+tape[i];return (h>>7)%3==0;}'

RUNTIME = RUNTIME.replace('/* ---- instructions a process may not use: written down, answered from the input, stepped over ---- */', RD + '/* ---- instructions a process may not use: written down, answered from the input, stepped over ---- */')      # the stand-in for RDSEED/RDRAND, answered from the tape


# 0.7.4, the owner's handoff "walk the C line by line" (31 Dec 2026), three gaps of the driver. All of it is in a driver
# only when its contract has `walked` (walked.py): every other driver is the text it was.
#   regs     the x87 and vector registers hold a fixed pattern at the call. FXSAVE and XSAVE store whatever is in them, and
#            the plain and the sanitized C left different things there: every such input was struck.
#   user     objects that are the user's memory (the walk saw an instruction with an exception-table entry touch them).
#            The input's last eight bytes say which of the user accesses fault (bit n: the n-th). Then those objects are
#            closed for the call; an instruction with an entry that touches one is counted and either recovers as the
#            kernel's table says or is let through for that one step. Any real fault at such an instruction recovers too.
#   placed   kernel variables the driver defines stand at the same address in every build (linker --defsym), so a
#            function that computes with such an address answers the same in the plain C, the sanitized C and the Rust.
WALKED_REGS = r"""
uint8_t anvil_xs[16384] __attribute__((aligned(64),used));void*anvil_tgt __attribute__((used));int anvil_xok __attribute__((used));
__attribute__((constructor)) static void xs_init(void){static uint8_t fx[512] __attribute__((aligned(16)));__asm__ volatile("fninit");__asm__ volatile("fxsave64 %0":"=m"(fx));
  for(int i=0;i<256;i++)fx[160+i]=0xd0+(i>>4);memcpy(anvil_xs,fx,512);uint64_t bv=3;memcpy(anvil_xs+512,&bv,8);
  unsigned a=1,b=0,cx=0,d=0;__asm__ volatile("cpuid":"+a"(a),"=b"(b),"+c"(cx),"=d"(d));(void)b;(void)d;anvil_xok=(cx>>27)&1;}
/* every state component the processor keeps for a process: x87 and SSE from the pattern, all others (the upper halves of
   the vector registers, mask registers) to their initial state. Not the protection keys (bit 9). */
__asm__(".text\n.globl anvil_regs\nanvil_regs:\n cmpl $0,anvil_xok(%rip)\n je 1f\n push %rax\n push %rdx\n movl $0xfffffdff,%eax\n movl $-1,%edx\n xrstor64 anvil_xs(%rip)\n pop %rdx\n pop %rax\n jmp *anvil_tgt(%rip)\n1: fxrstor64 anvil_xs(%rip)\n jmp *anvil_tgt(%rip)\n");
extern char anvil_regs[];
"""
# Only in a driver with a static variable of the unit itself: the compiler may have put it into read-only memory.
RDONLY = r"""
/* A table nothing writes to: the compiler puts it into read-only memory, `const` or not. Its contents are the C's own and stay;
   what the input holds for it goes to a stand-in nobody reads. */
static int rdonly(const void*p){static struct{uint64_t a,b;}r[64];static int n=-1;
  if(n<0){n=0;FILE*f=fopen("/proc/self/maps","r");char l[512];unsigned long long a,b;char m[8];
    while(f&&n<64&&fgets(l,sizeof l,f))if(sscanf(l,"%llx-%llx %7s",&a,&b,m)==3&&m[1]!='w'&&m[0]=='r'){r[n].a=a;r[n++].b=b;}if(f)fclose(f);}
  for(int i=0;i<n;i++)if((uint64_t)p>=r[i].a&&(uint64_t)p<r[i].b)return 1;return 0;}
"""
WALKED_AT = r"""
static const uint64_t AT[]={%s};
static void palloc(buf_t*b,size_t cap,uint64_t at){uint8_t*lo=(uint8_t*)((at-GUARD)&~4095ull),*hi=(uint8_t*)((at+cap+GUARD+4095)&~4095ull);
  static uint64_t up[W_NODES];static int nu;int k=0;while(k<nu&&up[k]!=at)k++;
  if(k==nu){if(mmap(lo,hi-lo,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_FIXED_NOREPLACE,-1,0)!=(void*)lo)_exit(97);up[nu++]=at;}
#ifdef SAN
  __asan_unpoison_memory_region(lo,hi-lo);
#endif
  b->cap=cap;b->shared=0;b->base=(uint8_t*)at;b->raw=b->base-GUARD;memset(b->raw,0xC3,GUARD);memset(b->base+cap,0xC3,GUARD);
#ifdef SAN
  __asan_poison_memory_region(lo,b->base-lo);__asan_poison_memory_region(b->base+cap,hi-b->base-cap);if(cap)__asan_unpoison_memory_region(b->base,cap);
#endif
}
"""
WALKED_USER = r"""
static uint64_t uf;static int u_n,u_on;static uint64_t u_last;static uint8_t*u_open;
extern const int32_t __start___ex_table[] __attribute__((weak)),__stop___ex_table[] __attribute__((weak));
static const int UN[]={%(ids)s-1};
#define UBASE 0x200000000000ull
static int u_is(int i){for(const int*p=UN;*p>=0;p++)if(*p==i)return 1;return 0;}
static size_t u_len(int i){return ((size_t)N[i].lead+N[i].size+N[i].room+4095)&~(size_t)4095;}
static void ualloc(int i){uint8_t*p=(uint8_t*)(UBASE+((uint64_t)i<<26));if(mmap(p,u_len(i),PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_FIXED,-1,0)!=(void*)p)_exit(97);
  B[i].base=B[i].raw=p;B[i].cap=(size_t)N[i].lead+N[i].size+N[i].room;B[i].shared=1;}
static void u_prot(int p){for(const int*q=UN;*q>=0;q++)mprotect(B[*q].base,u_len(*q),p);}
static void u_begin(void){u_n=0;u_last=0;u_open=0;u_on=uf!=0;if(u_on)u_prot(PROT_NONE);}
static void u_end(void){if(u_on){u_on=0;u_prot(PROT_READ|PROT_WRITE);}}
static int u_user(uint64_t a){for(const int*q=UN;*q>=0;q++){uint64_t b=(uint64_t)B[*q].base;if(b&&a>=b&&a<b+u_len(*q))return 1;}return 0;}
static uint64_t ex_fix(uint64_t rip,int*type){for(const int32_t*e=__start___ex_table;e&&e+2<__stop___ex_table;e+=3)if((uint64_t)e+e[0]==rip){*type=e[2];return (uint64_t)(e+1)+e[1];}return 0;}
/* what the kernel does when a marked instruction faults (arch/x86/mm/extable.c) */
static void ex_recover(ucontext_t*c,uint64_t fix,int type,int trap){greg_t*r=c->uc_mcontext.gregs;int k=type&0xff,imm=type>>16,reg=(type>>8)&15,fl=(type>>12)&15;
  if(fl&1)r[REG_RAX]=0;if(fl&2)r[REG_RDX]=0;
  if(k==2||k==15||k==18)r[REG_RAX]=trap;else if(k==17)*rg(c,reg)=(uint64_t)(int64_t)imm;else if(k==19)r[REG_RCX]=(uint64_t)imm*r[REG_RCX]+*rg(c,reg);
  r[REG_RIP]=fix;}
static int u_sig(int s,siginfo_t*si,void*uc){ucontext_t*c=uc;greg_t*r=c->uc_mcontext.gregs;
  if(s==SIGTRAP){if(!u_open)return 0;if(u_on)mprotect(u_open,4096,PROT_NONE);u_open=0;r[REG_EFL]&=~0x100ll;return 1;}
  if((s!=SIGSEGV&&s!=SIGBUS)||!si)return 0;uint64_t rip=r[REG_RIP],a=(uint64_t)si->si_addr;int type=0;uint64_t fix=ex_fix(rip,&type),sf=fix?0:fixup(rip);
  if(u_on&&si->si_code!=SI_KERNEL&&u_user(a)){
    if((fix||sf)&&rip!=u_last){u_last=rip;int n=u_n++;if(n<64&&((uf>>n)&1)){u_last=0;if(fix)ex_recover(c,fix,type,14);else r[REG_RIP]=sf;return 1;}}
    uint8_t*pg=(uint8_t*)(a&~4095ull);mprotect(pg,4096,PROT_READ|PROT_WRITE);if(fix||sf){u_open=pg;r[REG_EFL]|=0x100;}return 1;}
  if(fix){ex_recover(c,fix,type,si->si_code==SI_KERNEL&&!a?13:14);return 1;}
  return 0;}
"""

THUNK_ASM = r'''
void anvil_thunk_%(id)s(void){ev_open("%(n)s");ev_close();}
__asm__(".text\n.globl kc_%(n)s\nkc_%(n)s:\n push %%rbp\n mov %%rsp,%%rbp\n push %%rax\n push %%rcx\n push %%rdx\n push %%rsi\n push %%rdi\n push %%r8\n push %%r9\n push %%r10\n push %%r11\n"
 " and $-16,%%rsp\n cld\n call anvil_thunk_%(id)s\n lea -72(%%rbp),%%rsp\n pop %%r11\n pop %%r10\n pop %%r9\n pop %%r8\n pop %%rdi\n pop %%rsi\n pop %%rdx\n pop %%rcx\n pop %%rax\n pop %%rbp\n ret\n");
'''


def _q(s):
    return json.dumps(s, ensure_ascii=True)


def _it(bits, signed, bl=False):
    return '_Bool' if bl else ('int' if signed else 'uint') + f'{bits}_t'


def _look(i, a, args):
    """The contents of a local variable whose address goes to a call. A `const void *` next to a length is that many bytes."""
    if a.get('look'):
        return ''.join(f'ev_loc({n},a{i},{off},{size});' for n, (off, size) in enumerate(a['look'])) + f'ev_end(a{i});'
    if a['c'].replace(' ', '') == 'constvoid*':
        n = next((j for j in (i + 1, i - 1) if 0 <= j < len(args) and args[j]['kind'] == 'int' and args[j]['bits'] >= 32), None)
        if n is not None:
            return f'ev_raw(a{i},a{n});'
    return ''


def _stub(cname, s, w):
    """One recording function."""
    r = s['ret']
    rt = 'void' if r['kind'] == 'void' else 'void*' if r['kind'] == 'ptr' else 'unsigned __int128' if r['kind'] == 'pair' else _it(r['bits'], r['signed'], r.get('bool'))
    ps = ','.join((_it(a['bits'], a['signed'], a.get('bool')) if a['kind'] == 'int' else 'const void*') + f' a{i}' for i, a in enumerate(s['args'])) or 'void'
    if s.get('variadic') and s['args']:
        ps += ',...'
    if s.get('stops'):
        return f'void {cname}(void){{__builtin_trap();}}'
    if s.get('quiet'):
        return f'{rt} {cname}({ps}){{' + ('' if rt == 'void' else 'return 0;') + '}'
    b = f'ev_open({_q(s["name"])});'
    for i, a in enumerate(s['args']):
        if a.get('empty'):
            b += f'say({_q((", " if i else "") + "(no data)")});'
            continue
        b += f'ev_int({i},(uint64_t)a{i},{a["bits"]},{int(a["signed"])});' if a['kind'] == 'int' else f'ev_ptr({i},a{i},{int(bool(a.get("text")))});' + _look(i, a, s['args'])
    b += 'ev_close();'
    cv = r.get('conv')      # facts.py, contracts `+facts`: what the function's own code can return. One answer of the tape per call, as without.
    # In a third of the inputs (the whole tape decides, for the whole input: WILD) such a stand-in answers as it always
    # did, anything: the code that guards against an answer the kernel never gives is the function's code too and has to
    # be translated. In the others it answers by its rule, and the test gets past the first call.
    wild = 'wild_()'
    if r['kind'] == 'int' and cv:
        vals = sorted(cv['ints'], key=lambda v: (v != 0, v))      # 0 first: a calm tape answers 0 often, and 0 is mostly "it worked"
        err = '(uint64_t)-(int64_t)(1+(v>>24)%133)'
        b += f'if({wild})return ({rt})ans_int({r["bits"]},{int(bool(r.get("bool")))});uint64_t v=next();'
        if vals:
            b += f'static const uint64_t cv[]={{{",".join(f"{v & (2 ** 64 - 1):#x}ull" for v in vals)}}};unsigned k=(unsigned)((v>>8)%{len(vals) + int(cv.get("errno", False))});'
            b += (f'if(k=={len(vals)})return ({rt}){err};' if cv.get('errno') else '') + f'return ({rt})cv[k];'
        else:
            b += f'return ({rt}){err};'
    elif r['kind'] == 'int':
        b += f'return ({rt})ans_int({r["bits"]},{int(bool(r.get("bool")))});'
    elif r['kind'] == 'pair':
        b += 'uint64_t lo=next(),hi=next();return (unsigned __int128)hi<<64|lo;'
    elif r['kind'] == 'ptr' and cv:
        a = [*r['refs'], -1, -1]
        null, err, obj = int(cv['null']), int(cv['err'] and w['errptr']), int(cv['obj'] and a[0] >= 0)
        e = '(void*)(int64_t)-(int64_t)(1+(v>>8)%133)'
        b += f'if({wild})return ans_ptr({a[0]},{a[1]},{int(w["errptr"])});uint64_t v=next();unsigned k=v>>56;(void)k;'
        if obj:
            b += ('if(k==0x7E)return 0;' if null else '') + (f'if(k==0x7D)return {e};' if err else '') + f'return OB({a[1]}>=0&&(tp&1)?{a[1]}:{a[0]});'
        else:      # it never gives an object (or the test could make none): what is left
            b += f'if(k&1)return {e};return 0;' if null and err else f'return {e};' if err else 'return 0;'
    elif r['kind'] == 'ptr':
        a = [*r['refs'], -1, -1]
        b += f'return ans_ptr({a[0]},{a[1]},{int(w["errptr"])});'
    return f'{rt} {cname}({ps}){{{b}}}'


def _same_place(s):
    """Both C builds keep the objects at the same addresses, so code that computes with an address (a hash of a pointer, a page
    number) computes the same in both. The sanitizer learns the gaps between the objects by hand."""
    a, b = s.index('#ifdef SAN\n#define bfree free'), s.index('/* `shift` bytes')
    c, d = s.index('  b->raw=malloc('), s.index('#else\n  b->raw=area(')
    if not a < b < c < d:
        raise AssertionError('driver.py changed shape: balloc')
    return s[:a] + r'''
#define AREA ((uint8_t*)0x100000000000ull)
#define SIDE 0x80000000ull
#define ROOM 0x1000000ull
#ifdef SAN
#define LOW SIDE            /* the lower half of the empty space is the sanitizer's own */
void __asan_poison_memory_region(void const volatile*,size_t);void __asan_unpoison_memory_region(void const volatile*,size_t);
#else
#define LOW 0
#endif
static size_t area_at;static int area_ok;
static uint8_t*area(size_t n){
  if(!area_ok){if(mmap(AREA+LOW,2*SIDE+ROOM-LOW,PROT_NONE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_NORESERVE|MAP_FIXED_NOREPLACE,-1,0)!=(void*)(AREA+LOW))_exit(97);
    if(mprotect(AREA+SIDE,ROOM,PROT_READ|PROT_WRITE))_exit(97);area_ok=1;}
  n=(n+15)&~(size_t)15;if(area_at+n>ROOM)_exit(97);uint8_t*p=AREA+SIDE+area_at;area_at+=n;return p;}
static void bfree(void*p){(void)p;}
''' + s[b:c] + r'''  {size_t all=cap+2*GUARD+shift;b->raw=area(all);__asan_unpoison_memory_region(b->raw,all);memset(b->raw,0xC3,all);b->base=b->raw+GUARD+shift;
   __asan_poison_memory_region(b->raw,GUARD+shift);__asan_poison_memory_region(b->base+cap,GUARD);if(cap)__asan_unpoison_memory_region(b->base,cap);}
''' + s[d:]


def generate(c, symbol):
    w, ps, r = c['world'], c['params'], c['ret']
    wk = c.get('walked') or {}
    placed, user = wk.get('placed') or {}, wk.get('user') or []
    runtime = RUNTIME
    if wk.get('regs'):
        runtime += WALKED_REGS
    if user:
        for a, b in (('/* ---- one call ---- */', WALKED_USER % dict(ids=''.join(f'{i},' for i in user)) + '/* ---- one call ---- */'),
                     ('else balloc(&B[i],(size_t)n->lead+n->size+n->room);', 'else if(u_is(i))ualloc(i);else balloc(&B[i],(size_t)n->lead+n->size+n->room);'),
                     ('for(int i=0;i<W_TAPE*8;i++)tape[i]=take(1);tp=0;}', 'for(int i=0;i<W_TAPE*8;i++)tape[i]=take(1);tp=0;uf=take(8);}')):
            if runtime.count(a) != 1:
                raise AssertionError('worlddrv.py changed shape: ' + a)
            runtime = runtime.replace(a, b)
    rt = 'void' if r['kind'] == 'void' else 'void*' if r['kind'] == 'ptr' else _it(r['bits'], r['signed'], r['kind'] == 'bool')
    if any(not g['define'] for g in w['globals']):
        for x, y in (('if(n->sym){B[i].base=n->sym;', 'if(n->sym&&rdonly(n->sym))zone(n->sym,n->size,n->name);if(n->sym&&!rdonly(n->sym)){B[i].base=n->sym;'),
                     ('static void prepare_nodes(void){', RDONLY + 'static void prepare_nodes(void){')):
            if runtime.count(x) != 1:
                raise AssertionError('worlddrv.py changed shape: ' + x)
            runtime = runtime.replace(x, y)
    if wk.get('at'):      # objects at the addresses they had in the walk, so that the C's own sums with addresses lead to the same objects
        at = {int(i): x for i, x in wk['at']}
        for x, y in (('else balloc(&B[i],(size_t)n->lead+n->size+n->room);', 'else if(AT[i])palloc(&B[i],(size_t)n->lead+n->size+n->room,AT[i]);else balloc(&B[i],(size_t)n->lead+n->size+n->room);'),
                     ('static void prepare_nodes(void){', WALKED_AT.replace('%s', ','.join(f'{at.get(i, 0):#x}ull' for i in range(max(1, len(w['nodes']))))) + 'static void prepare_nodes(void){')):
            if runtime.count(x) != 1:
                raise AssertionError('worlddrv.py changed shape: ' + x)
            runtime = runtime.replace(x, y)
    proto = ', '.join(ctype(p) if p['role'] == 'int' else 'const void*' for p in ps) or 'void'
    L = [_same_place(PRELUDE), '#include <sys/time.h>', f'#define W_NODES {max(1, len(w["nodes"]))}', f'#define W_TAPE {W.TAPE}',
         '#ifdef FUZZ\n#define W_HANG SIGVTALRM\n#else\n#define W_HANG SIGALRM\n#endif', 'extern void*const FN[];', runtime,
         f'typedef {rt} target_fn({proto});', f'extern target_fn *const {symbol};']
    # kernel state: the unit's own variables through the pointers world.exposed() added, the others defined here
    syms = {}
    for i, g in enumerate(w['globals']):
        n = w['nodes'][g['node']]
        if g['define'] and g['sym'] in placed:      # at its fixed address (oracle.linkflags), mapped before anything runs
            L.append(f'extern char g_{i}[] __asm__("kc_{g["sym"]}");__attribute__((constructor)) static void place_{i}(void){{'
                     f'if(mmap((void*){placed[g["sym"]]:#x}ull,{(n["size"] + 4095) // 4096 * 4096},PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_FIXED_NOREPLACE,-1,0)!=(void*){placed[g["sym"]]:#x}ull)_exit(97);}}')
        elif g['define']:
            L.append(f'char g_{i}[{n["size"]}] __asm__("kc_{g["sym"]}") __attribute__((aligned(64),used));')
        else:
            L.append(f'extern char g_{i}[] __asm__("kc_{g["sym"]}");')
        syms[g['node']] = f'g_{i}'
    for i, k in enumerate(w['consts']):
        L.append(f'extern char q_{i}[] __asm__("kc_{k["sym"]}");')
    if any(s['ret'].get('conv') for s in (*w['stubs'], *w['fns'])):
        L.append(WILD)
    for i, s in enumerate(w['stubs']):
        L.append(_stub(f's_{i}', s, w).replace(f' s_{i}(', f' __attribute__((used,noinline)) s_{i}(', 1))
        L.append(f'__asm__(".globl kc_{s["name"]}\\n.set kc_{s["name"]}, s_{i}\\n");')
    for i, s in enumerate(w['fns']):
        L.append('static ' + _stub(f'f_{i}', s, w))
    L.append('void*const FN[]={' + ','.join([*(f'f_{i}' for i in range(len(w['fns']))), '0']) + '};')
    fixes = []
    for a in w['asm']:
        if a in W.THUNK:
            L.append(THUNK_ASM % dict(n=a, id=a))
        else:
            L.append(f'__asm__(".text\\n.globl kc_{a}\\nkc_{a}: {W.ASM[a]}\\n");')
            m = re.match(r'__(get|put)_user_', a)
            fix = ('xorl %edx,%edx; movl $-14,%eax; ret' if m.group(1) == 'get' else 'movl $-14,%ecx; ret') if m else 'ret' if a.startswith('rep_') else ''
            if fix:      # a bad user address: what the exception table does in the kernel
                L.append(f'__asm__(".text\\n.globl fix_{a}\\nfix_{a}: {fix}\\n");extern char at_{a}[] __asm__("kc_{a}"),fix_{a}[] __asm__("fix_{a}");')
                fixes.append(f'if(ip==(uint64_t)at_{a})return (uint64_t)fix_{a};')
    L.append('static uint64_t fixup(uint64_t ip){(void)ip;' + ''.join(fixes) + 'return 0;}')
    for n in w['nodes']:
        i = n['id']
        hot = []
        for h in n['hot']:
            if h['kind'] == 'bits':
                hot.append(f'{{{h["bit"] // 8},{8 if h["width"] > 32 else 4},{h["bit"] % 8},{h["width"]},{_q(h["path"])}}}')
            else:
                hot.append(f'{{{h["off"]},{h["bits"] // 8 if h["kind"] == "int" else h["size"]},0,0,{_q(h["path"])}}}')
        ptr = [f'{{{p["off"]},{dict(self=1, node=2, fn=3)[p["to"]]},{int(p["choice"])},{p["at"] if p["to"] == "self" else p["ref"]},{_q(p["path"])}}}' for p in n['ptrs']]
        L.append(f'static const hot_t H{i}[]={{{",".join(hot) or "{0}"}}};static const ptr_t P{i}[]={{{",".join(ptr) or "{0}"}}};'
                 f'static const run_t R{i}[]={{{",".join(f"{{{a},{k}}}" for a, k in n["fill"]) or "{0}"}}};')
    quiet = {g['node'] for g in w['globals'] if g['quiet']}
    L.append('const node_t N[]={' + ','.join(
        [f'{{{_q(n["name"])},{n["size"]},{int(n["kind"] == "str")},{int(n["id"] in quiet)},H{n["id"]},{len(n["hot"])},P{n["id"]},{len(n["ptrs"])},R{n["id"]},{len(n["fill"])},{syms.get(n["id"], 0)},{n.get("lead", 0)},{n.get("room", 0)},{_q("the bytes before " + n["name"])},{_q("the bytes behind " + n["name"])}}}'
         for n in w['nodes']] + ['{0}']) + f'}};const int NN={len(w["nodes"])};')
    ls = [f'{{{n["id"]},{l["off"]},{l["at"]},{l["refs"][0]},{(l["refs"] + [-1])[1]}}}' for n in w['nodes'] for l in n.get('lists', [])]
    L.append(f'const list_t LS[]={{{",".join(ls) or "{0}"}}};const int NL={len(ls)};')
    L += ['static void run_one(const uint8_t*b,size_t n,FILE*o,int verbose){', '  blob=b;blen=n;pos=0;char line[4096];int w=0;uint64_t here=0;stk=(uint8_t*)&here;talk=verbose;vo=o;',
          f'  {{static const uint8_t none[{len(c["world"]["nodes"]) + len(ps) + 2}];gv=none;if(blen>=(size_t)NN+{len(ps) + 9}&&!memcmp(blob+blen-8,"ANVILGN1",8)){{blen-=NN+{len(ps) + 9};gv=blob+blen;}}}}',
          '  im=0;iml=0;if(blen>=12&&!memcmp(blob+blen-8,"ANVILIM1",8)){uint32_t k;memcpy(&k,blob+blen-12,4);if(k<=blen-12){blen-=12+k;im=blob+blen;iml=k;}}',
          '  zc=0;zlo=zhi=0;tn=0;th=1469598103934665603ull;events=0;lost=0;area_at=0;']
    ints = [i for i, p in enumerate(ps) if p['role'] == 'int']
    bufs = [i for i, p in enumerate(ps) if p['role'] == 'buf']
    for i in ints:
        L.append(f'  uint64_t i{i}=take(8);' + (f'i{i}%={MAXCAP + 1};' if ps[i].get('governs') else f'i{i}&=1;' if ps[i].get('bool') else ''))
    for i in bufs:
        p, ln = ps[i], ps[i]['len']
        L.append(f'  buf_t b{i};uint8_t alias{i}=take(1);uint64_t own{i}=take(2);(void)alias{i};(void)own{i};')
        new = f'balloc_at(&b{i},cap,alias{i}>=128?0:(alias{i}>>4)/{p["shift"]}*{p["shift"]});' if p.get('shift') else f'balloc(&b{i},cap);'
        if ln == 'cstr':
            L.append(f'  {{size_t len=own{i}%{MAXSTR + 1};size_t cap=len+1+{0 if p["const"] else SLACK};{new}for(size_t k=0;k<len;k++){{uint8_t ch=take(1);b{i}.base[k]=ch?ch:1;}}'
                     f'b{i}.base[len]=0;for(size_t k=len+1;k<cap;k++)b{i}.base[k]=0xA5;}}')
        else:
            size = f'(size_t)i{ln["by"]}*{p["elem"]}' if 'by' in ln else str(ln['fixed'] * p['elem'])
            L.append(f'  {{size_t cap={size};{new}for(size_t k=0;k<cap;k++)b{i}.base[k]=take(1);}}')
        L.append(f'  zone(b{i}.base,b{i}.cap?b{i}.cap:1,{_q(p["name"])});')
    for i, k in enumerate(w['consts']):
        L.append(f'  zone(q_{i},{k["size"]},{_q(k["sym"])});')
    for i, s in enumerate(w['stubs']):
        L.append(f'  zone((void*)s_{i},1,{_q(s["name"])});')
    for i, s in enumerate(w['fns']):
        L.append(f'  zone((void*)f_{i},1,{_q(s["name"])});')
    pc = [n for n in w['nodes'] if n['name'] == '__preempt_count' and n['size'] in (4, 8)]
    # The last byte of the end piece puts the preempt counter where one step decides: 1 = 0 (a disable and enable pair ends
    # at zero and calls the scheduler), 2 = 1 (a lone enable does), 3 and 4 = the same with "no reschedule needed" (its
    # top bit). The whole counter is written: it is 64 bits wide in the lab's kernel (`decq`), 32 in older ones.
    top = pc and 1 << (pc[0]['size'] * 8 - 1)
    # A recorded input (real.py): the integer arguments, then for every object one byte (1: its bytes follow, and one byte
    # for each pointer the contract names: 1 NULL, 2 the test's own object as the contract says, 0 as recorded). Lists are
    # emptied. A pointer the contract does not name keeps the kernel's address, which is no memory here.
    real = ''.join(f'if(e-p>=8){{memcpy(&i{i},p,8);p+=8;' + (f'i{i}%={MAXCAP + 1};' if ps[i].get('governs') else f'i{i}&=1;' if ps[i].get('bool') else '') + '}' for i in ints)
    real = (f'if(im){{const uint8_t*p=im,*e=im+iml;static uint8_t got[{len(w["nodes"]) + 1}];memset(got,0,sizeof got);' + real +
            'for(int i=0;i<NN&&p<e;i++){const node_t*n=&N[i];if(*p++!=1)continue;if((size_t)(e-p)<(size_t)n->size+n->np)break;'
            'uint8_t*b=OB(i);memcpy(b,p,n->size);p+=n->size;got[i]=1;for(int k=0;k<n->np;k++){const ptr_t*q=&n->ptr[k];int c=*p++;'
            'if(c==1)setp(b,q->off,0);else if(c==2)setp(b,q->off,q->to==1?b+q->ref:q->to==2?OB(q->ref):(const uint8_t*)FN[q->ref]);}}'
            # a list one of whose parts was recorded: its links are the kernel's now, so it is empty and its entries stand alone
            'for(int i=0;i<NL;i++){const list_t*l=&LS[i];if(!got[l->node]&&!got[l->a]&&!(l->b>=0&&got[l->b]))continue;uint8_t*h=OB(l->node)+l->off;setp(h,0,h);setp(h,8,h);'
            'for(int k=0;k<(l->b>=0?2:1);k++){uint8_t*x=OB(k?l->b:l->a)+l->at;setp(x,0,x);setp(x,8,x);}}}')
    L.append('  prepare_nodes();' + real + (f'if(gv[NN+{len(ps)}]>=1&&gv[NN+{len(ps)}]<=4){{static const uint64_t at[]={{0,1,{top}ull,{top | 1}ull}};memcpy(B[{pc[0]["id"]}].base,&at[gv[NN+{len(ps)}]-1],{pc[0]["size"]});}}' if pc else '')
             + 'for(int i=0;i<NN;i++){was[i]=malloc(B[i].cap+1);memcpy(was[i],B[i].base,B[i].cap);}')
    for i in bufs:
        L.append(f'  b{i}.before=canon(b{i}.base,b{i}.cap,0);')
    L.append('  if(verbose){fprintf(o,"args:");')
    for i, p in enumerate(ps):
        if p['role'] == 'int':
            L.append(f'    fprintf(o," {p["name"]}={"%lld" if p["signed"] else "%llu"}",({"long long" if p["signed"] else "unsigned long long"})({ctype(p)})i{i});')
        elif p['role'] == 'buf':
            L.append(f'    fprintf(o," {p["name"]}=");show(o,b{i}.base,{f"strlen((char*)b{i}.base)" if p["len"] == "cstr" else f"b{i}.cap"});')
    for i, p in enumerate(ps):
        if p['role'] in ('node', 'buf'):
            L.append(f'    if(gv[NN+{i}]==1)fprintf(o," {p["name"]}=NULL(the argument itself)");')
    L.append('    for(int i=0;i<NN;i++)if(gv[i]){fprintf(o," (bytes of the objects that are not listed hold varied values in this input)");break;}')
    L.append('''    fprintf(o,"\\n");int left=40;for(int i=0;i<NN&&left>0;i++){const node_t*n=&N[i];if(n->quiet)continue;fprintf(o,"  %s: {",n->name);
      for(int k=0;k<n->nh&&left>0;k++){const hot_t*h=&n->hot[k];if(h->width){uint64_t v=0;int by=(h->bit+h->width+7)/8;if(by<=8){memcpy(&v,OB(i)+h->off,by);v=(v>>h->bit)&(h->width==64?~0ull:((1ull<<h->width)-1));}fprintf(o,"%s=%llu ",h->path,(unsigned long long)v);left--;}
        else if(h->n<=8){uint64_t v=0;memcpy(&v,OB(i)+h->off,h->n);if(v){fprintf(o,"%s=%#llx ",h->path,(unsigned long long)v);left--;}}else{fprintf(o,"%s=",*h->path?h->path:"bytes");show(o,OB(i)+h->off,h->n>24?24:h->n);fputc(' ',o);left--;}}
      for(int k=0;k<n->np;k++){uint64_t v;memcpy(&v,OB(i)+n->ptr[k].off,8);if(!v)fprintf(o,"%s=NULL ",n->ptr[k].path);}
      fprintf(o,"}\\n");}fprintf(o,left>0?"":"  (list cut off here: more fields are set)\\n");fprintf(o,"  (integer fields not listed are 0; pointers not listed lead to the objects described in the task)\\n");fflush(o);}''')
    args = ', '.join(f'({ctype(p)})i{i}' if p['role'] == 'int' else f'(gv[NN+{i}]==1?(uint8_t*)0:b{i}.base)' if p['role'] == 'buf' else f'(gv[NN+{i}]==1?(uint8_t*)0:OB({p["node"]})+{p.get("at", 0)})' if p['role'] == 'node' else f'(const void*)f_{p["fn"]}' for i, p in enumerate(ps))
    pre, post = ('u_begin();' if user else '') + 'tsc(0);', 'tsc(1);' + ('u_end();' if user else '')
    call = f'(anvil_tgt=(void*){symbol},(target_fn*)(void*)anvil_regs)' if wk.get('regs') else symbol
    if r['kind'] == 'void':
        L.append(f'  {pre}{call}({args});{post}w+=snprintf(line+w,sizeof line-w,"void");')
    elif r['kind'] == 'ptr':
        L.append(f'  {pre}uint64_t r=(uint64_t){call}({args});{post}{{size_t m=tn;uint64_t h=th;if(tn>sizeof tr-600)m=tn=0;say_word(r,1);w+=snprintf(line+w,sizeof line-w,"%.*s",(int)(tn-m),tr+m);tn=m;th=h;}}')
    else:
        bits = 8 if r['kind'] == 'bool' else r['bits']
        L.append(f'  {pre}uint64_t r=(uint64_t)(uint{bits}_t){call}({args});{post}')
        L.append(f'  {{size_t q;if({int(bits == 64)}&&zfind(r,&q)!=-1){{size_t m=tn;uint64_t h=th;if(tn>sizeof tr-600)m=tn=0;say_word(r,1);w+=snprintf(line+w,sizeof line-w,"%.*s",(int)(tn-m),tr+m);tn=m;th=h;}}else w+=snprintf(line+w,sizeof line-w,"%llx",(unsigned long long)r);}}')
    L.append('  {uint64_t h=memory(1);w+=snprintf(line+w,sizeof line-w," calls=%u:%016llx mem=%016llx",events,(unsigned long long)th,(unsigned long long)h);}')
    L.append('  for(int i=0;i<NN&&w<3300;i++)if(!N[i].quiet&&changed(i))w+=snprintf(line+w,sizeof line-w," %.60s",N[i].name);')
    for i in bufs:
        p = ps[i]
        mark = '!const-written:' if p['const'] else ''
        L.append(f'  if(canon(b{i}.base,b{i}.cap,1)!=b{i}.before)w+=snprintf(line+w,sizeof line-w," {mark}{p["name"]}=%016llx",(unsigned long long)canon(b{i}.base,b{i}.cap,1));')
        L.append(f'  if(guard_bad(&b{i}))w+=snprintf(line+w,sizeof line-w," !wrote-outside:{p["name"]}");')
    L.append('  for(int i=0;i<NN&&w<3700;i++)if(guard_bad(&B[i]))w+=snprintf(line+w,sizeof line-w," !wrote-outside:%.60s",N[i].name);')
    L.append('  if(lost)w+=snprintf(line+w,sizeof line-w," !ptr-outside");')
    L.append('  line[w++]=\'\\n\';if(verbose){fprintf(o,"  returned ");}fwrite(line,1,w,o);if(verbose)tell(o,"  after: ");')
    for i in bufs:
        L.append(f'  bfree(b{i}.raw);')
    L += ['  finish_nodes();', '}']
    guard = 'em_sig=s;if((s==SIGSEGV||s==SIGILL||s==SIGTRAP)&&emulate(uc))return;'
    if user:
        guard = 'if(u_sig(s,si,uc))return;' + guard
    main = MAIN.replace('{(void)uc;char m[16];', '{' + guard + 'tsc(1);char m[16];')      # leaving runs the sanitizer, which reads the counter
    main = main.replace('alarm(2);run_one(v[i],l[i],stdout,1)', '''static char alt[1<<16];stack_t ss={.ss_sp=alt,.ss_size=sizeof alt};sigaltstack(&ss,0);
    struct sigaction sa;memset(&sa,0,sizeof sa);sa.sa_sigaction=on_show;sa.sa_flags=SA_ONSTACK|SA_SIGINFO;sigaction(SIGSEGV,&sa,0);sigaction(SIGILL,&sa,0);sigaction(SIGTRAP,&sa,0);alarm(2);run_one(v[i],l[i],stdout,1)''')
    # A kernel function may wait for ever on some inputs (a timer that is moving, a lock that is held). Those inputs are not
    # the function's; the others are. So a wait costs a sixteenth of a second of processor time, and many are allowed.
    # The sanitized build gets four times that (0.6.2): it is two to three times slower, and with eight checks side by side half
    # of a heavy function's inputs ran out of time there, so which inputs counted changed from run to run (`do_user_addr_fault`).
    for a, b in (('alarm(1);run_one(v[i],l[i],o,0);', '{struct itimerval t={{0,0},{0,\n#ifdef SAN\n250000\n#else\n60000\n#endif\n}};setitimer(ITIMER_PROF,&t,0);}run_one(v[i],l[i],o,0);'),
                 ('SIGALRM,SIGTRAP}', 'SIGALRM,SIGPROF,SIGTRAP}'), ('char m[16];int n=0;', 'char m[16];int n=0;if(s==SIGPROF)s=SIGALRM;'),
                 ('strikes>=5||hangs>=12', 'strikes>=25||hangs>=150')):
        if main.count(a) != 1:
            raise AssertionError('driver.py changed shape: ' + a)
        main = main.replace(a, b)
    main = 'static void on_show(int s,siginfo_t*si,void*uc){(void)si;' + guard + 'tsc(1);fflush(stdout);signal(s,SIG_DFL);raise(s);_exit(99);}\n' + main
    fuzz = FUZZ_MAIN.replace('static void on_fz(int s){(void)s;', 'static void on_fz(int s,siginfo_t*si,void*uc){(void)si;' + guard + 'tsc(1);').replace('sa.sa_handler=on_fz;sa.sa_flags=SA_ONSTACK;', 'sa.sa_sigaction=on_fz;sa.sa_flags=SA_ONSTACK|SA_SIGINFO;')
    if guard not in main.split('int main')[0].split('on_sig')[1] or guard not in fuzz or 'on_show;' not in main:
        raise AssertionError('driver.py changed shape: worlddrv.py must follow')
    L.append('#ifdef FUZZ' + fuzz + '#else\n' + main + '#endif')
    return '\n'.join(L)
