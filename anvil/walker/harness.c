/* SPDX-License-Identifier: GPL-2.0-only */
/* Runs one C function that knows nothing about its surroundings, one instruction at a time where it touches memory.
   Every object is a stretch of addresses nothing lies at. The first touch of a page is caught, written down and only then
   given memory; each word of fresh memory holds a number of its own that is also the address of a further empty stretch,
   so a pointer that is followed leads to a new object, and a value that is compared says where it was read. */
#define _GNU_SOURCE
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdio_ext.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/time.h>
#include <ucontext.h>
#include <unistd.h>
#include <fcntl.h>
typedef uint64_t u64; typedef uint8_t u8;
static void done(int code);static FILE*L;static int maxsteps=25000;      /* a run with more steps counts as never ending; WALK_STEPS sets it */
#define SAY(...) do{fprintf(L,__VA_ARGS__);}while(0)
#define STRETCH (1ull<<20)
#define BASE 0x400000000000ull
#define TOP  0x420000000000ull
#define GLOB 0x10000000ull
#define MAXO 4096
#define MAXW (1<<21)
struct obj{u64 at;char path[120];} O[MAXO];int no;
static u64 *word;static u64 nw=1;                 /* number of a fresh word -> its address */
struct pg{u64 at;int open;u8*was;} P[8192];int np;
struct set{char path[120];u64 off;int size;u64 v;int how;} S[4096];int ns;      /* how: 0 a value, 1 the address of the memory of a page, 2 a table entry for it with these flags */
static char made[600][120];static int nmade;      /* objects that begin here: arguments, answers */
static u64 fresh(const char*nm){if(nmade>=600){SAY("T full\n");done(6);}snprintf(made[nmade],120,"%s",nm);word[nw]=++nmade;return nw++;}
struct ans{char name[120];int nth;u64 v;int fresh;} A[512];int na;static struct{char name[120];int n;} calls[600];static int ncalls;
static u64 arg[6],bad[64];static int nbad,uses,steps;static int out[2];
extern const struct{const char*name;} STUBS[];extern const int NSTUBS;
extern const struct{const char*name;u64 at;} GLOBALS[];extern const int NGLOBALS;
extern u64 ENTRY(u64,u64,u64,u64,u64,u64);
extern const int32_t __start___ex_table[] __attribute__((weak)),__stop___ex_table[] __attribute__((weak));
/* Memory as the kernel lays it out: a stretch is also a run of `struct page`, and the pages it describes lie at MEM. So the C's own
   sums (page to number, number to address, table entry to table) lead from one object to the next, as they do in a kernel. */
#define MEM 0x500000000000ull
#define MEMTOP 0x700000000000ull
static u64 token(u64 id){return BASE+(id<<20)+((id&0x1fff)<<6);}
static int inside(u64 a){return (a>=BASE&&a<TOP)||(a>=MEM&&a<MEMTOP)||(a>=GLOB&&a<GLOB+NGLOBALS*STRETCH);}
static u64 low(u64 a){return a>=MEM&&a<MEMTOP?a&~((STRETCH<<6)-1):a&~(STRETCH-1);}
static struct obj*find(u64 a){for(int i=0;i<no;i++)if(low(O[i].at)==low(a))return O+i;return 0;}
static u64 memof(u64 id){return MEM+((token(id)-BASE)>>6<<12);}      /* the memory of the page `token(id)` is the struct of */
static struct obj*add(u64 at,const char*path){if(no>=MAXO){SAY("T full\n");done(6);}O[no].at=at;snprintf(O[no].path,sizeof O[no].path,"%s",path);SAY("O %s %llx\n",path,(unsigned long long)at);return O+no++;}
static struct obj*object(u64 a){
  struct obj*o=find(a);if(o)return o;
  if(a<BASE){int i=(a-GLOB)/STRETCH;char p[130];snprintf(p,sizeof p,"%s",GLOBALS[i].name);return add(GLOBALS[i].at,p);}
  int m=a>=MEM&&a<MEMTOP;u64 id=m?(a-MEM)>>26:(a-BASE)>>20;if(id>=nw||!word[id])return 0;
  u64 from=word[id];struct obj*q=find(from);char p[300];const char*pre=m?"mem:":"";
  if(from<4096)snprintf(p,sizeof p,"%s%s",pre,made[from-1]);else snprintf(p,sizeof p,"%s%s.%llx",pre,q?q->path:"?",(unsigned long long)(from-(q?q->at:0)));
  return add(m?memof(id):token(id),p);}
static u64 *orig;static u64 token_was(u64 a){return orig[(a&4095)/8];}
static void put(u64 pageat){       /* what is set for this page, over the numbers */
  for(int i=0;i<ns;i++){struct obj*o=0;for(int k=0;k<no;k++)if(!strcmp(O[k].path,S[i].path))o=O+k;if(!o)continue;
    u64 a=o->at+S[i].off;for(int b=0;b<S[i].size;b++)if(((a+b)&~4095ull)==pageat)*(u8*)(a+b)=b<8?S[i].v>>(8*b):0;
    if(S[i].how&&(a&~4095ull)==pageat){u64 id=(token_was(a)-BASE)>>20,m=memof(id);*(u64*)a=S[i].how==1?m:(m-MEM)|S[i].v;}}}
static struct pg*page(u64 a){u64 p=a&~4095ull;for(int i=0;i<np;i++)if(P[i].at==p)return P+i;return 0;}
static struct pg*make(u64 a){struct pg*g=page(a);if(g)return g;u64 p=a&~4095ull;if(np>=8192){SAY("T full\n");done(6);}
  if(mmap((void*)p,4096,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_FIXED_NOREPLACE,-1,0)!=(void*)p)return 0;
  static u64 o_[512];orig=o_;for(int i=0;i<512;i++){if(nw>=MAXW){SAY("T full\n");done(6);}word[nw]=p+8*i;o_[i]=((u64*)p)[i]=token(nw++);}
  put(p);P[np].at=p;P[np].open=1;P[np].was=malloc(4096);return P+np++;}
static u64 fixup(u64 rip,int*type){for(const int32_t*e=__start___ex_table;e+2<__stop___ex_table;e+=3)if((u64)e+e[0]==rip){*type=e[2];return (u64)(e+1)+e[1];}return 0;}
static greg_t*reg_of(ucontext_t*u,int r){static const int m[16]={REG_RAX,REG_RCX,REG_RDX,REG_RBX,REG_RSP,REG_RBP,REG_RSI,REG_RDI,REG_R8,REG_R9,REG_R10,REG_R11,REG_R12,REG_R13,REG_R14,REG_R15};return &u->uc_mcontext.gregs[m[r&15]];}
/* what the kernel does when a marked instruction faults (arch/x86/mm/extable.c) */
static void recover(ucontext_t*c,u64 fix,int type,int trap){greg_t*r=c->uc_mcontext.gregs;int k=type&0xff,imm=type>>16,reg=(type>>8)&15,fl=(type>>12)&15;
  if(fl&1)r[REG_RAX]=0;if(fl&2)r[REG_RDX]=0;
  if(k==2||k==15||k==18)r[REG_RAX]=trap;
  else if(k==17)*reg_of(c,reg)=(int64_t)imm;
  else if(k==19)r[REG_RCX]=(uint64_t)imm*r[REG_RCX]+*reg_of(c,reg);
  r[REG_RIP]=fix;}
static void where(char*b,u64 a){struct obj*o=find(a);if(o)sprintf(b,"%s %llx",o->path,(unsigned long long)(a-o->at));else sprintf(b,"? %llx",(unsigned long long)a);}
static u64 answer(const char*nm,int n){for(int i=0;i<na;i++)if(!strcmp(A[i].name,nm)&&(A[i].nth==n||A[i].nth<0)){if(!A[i].fresh)return A[i].v;
  char q[120];snprintf(q,sizeof q,"ret:%s.%d",nm,n);u64 id=fresh(q);object(token(id));return token(id);}return 0;}
static int count(const char*nm){for(int i=0;i<ncalls;i++)if(!strcmp(calls[i].name,nm))return calls[i].n++;if(ncalls>=600){SAY("T full\n");done(6);}snprintf(calls[ncalls].name,120,"%s",nm);calls[ncalls].n=1;ncalls++;return 0;}
static u64 called(const char*nm,u64*a,int k){int n=count(nm);if((steps+=10)>maxsteps){SAY("T steps\n");done(6);}for(int i=0;i<k;i++)if(inside(a[i]))object(a[i]);SAY("K %s %d",nm,n);char w[200];
  for(int i=0;i<k;i++){if(inside(a[i])&&object(a[i])){where(w,a[i]);SAY(" [%s]",w);}else SAY(" %llx",(unsigned long long)a[i]);}SAY("\n");return answer(nm,n);}
/* instructions a program may not use: written down, answered like a call, stepped over */
static int privileged(greg_t*r){u8*p=(u8*)r[REG_RIP];u64 v,a[2]={(u64)r[REG_RCX],0};
  if(*p==0xFA||*p==0xFB||*p==0xF4){called(*p==0xFA?"!cli":*p==0xFB?"!sti":"!hlt",a,0);r[REG_RIP]++;return 1;}
  if(p[0]!=0x0f)return 0;
  switch(p[1]){case 0x30:a[1]=((u64)r[REG_RDX]<<32)|(uint32_t)r[REG_RAX];called("!wrmsr",a,2);r[REG_RIP]+=2;return 1;
    case 0x32:case 0x33:v=called(p[1]==0x32?"!rdmsr":"!rdpmc",a,1);r[REG_RAX]=(uint32_t)v;r[REG_RDX]=v>>32;r[REG_RIP]+=2;return 1;
    case 0x06:case 0x08:case 0x09:called("!cache",a,0);r[REG_RIP]+=2;return 1;
    case 0x01:if(p[2]==0xCA||p[2]==0xCB){r[REG_RIP]+=3;return 1;}return 0;}
  return 0;}
static void done(int code){fflush(L);_exit(code);}
static void on_segv(int s,siginfo_t*si,void*uc){ucontext_t*c=uc;greg_t*r=c->uc_mcontext.gregs;u64 a=(u64)si->si_addr,rip=r[REG_RIP];char w[200];(void)s;
  int type=0;u64 fix=fixup(rip,&type);
  if(rip==a&&inside(a)&&object(a)){      /* a call through a pointer that lies in an object: a function we do not know */
    u64 v[6]={(u64)r[REG_RDI],(u64)r[REG_RSI],(u64)r[REG_RDX],(u64)r[REG_RCX],(u64)r[REG_R8],(u64)r[REG_R9]};char nm[130];snprintf(nm,sizeof nm,"@%s",object(a)->path);
    u64 back=called(nm,v,6);r[REG_RIP]=*(u64*)r[REG_RSP];r[REG_RSP]+=8;r[REG_RAX]=back;if(++steps>maxsteps){SAY("T steps\n");done(6);}return;}
  if(si->si_code==SI_KERNEL&&!a&&privileged(r))return;
  if(si->si_code==SI_KERNEL&&!a){SAY("G %llx\n",(unsigned long long)rip);
    if(fix){SAY("X %llx\n",(unsigned long long)rip);recover(c,fix,type,13);return;}done(3);}
  if(!inside(a)){SAY("Z %llx %llx %d\n",(unsigned long long)rip,(unsigned long long)a,!!(r[REG_ERR]&2));if(fix){SAY("X %llx\n",(unsigned long long)rip);recover(c,fix,type,14);return;}done(4);}
  if(!object(a)){SAY("Z %llx %llx %d\n",(unsigned long long)rip,(unsigned long long)a,!!(r[REG_ERR]&2));done(4);}
  where(w,a);
  static u64 last;static int same;if(rip!=last){last=rip;same=0;}
  if(fix&&!same){      /* a line that may fault on user memory: the plan says which one does */
    int n=uses++;SAY("U %llx %s %d %d\n",(unsigned long long)rip,w,!!(r[REG_ERR]&2),n);
    for(int i=0;i<nbad;i++)if(bad[i]==(u64)n){SAY("X %llx\n",(unsigned long long)rip);last=0;
      recover(c,fix,type,14);return;}
    same=1;}
  struct pg*g=make(a);if(!g){SAY("M %llx\n",(unsigned long long)a);done(5);}
  mprotect((void*)g->at,4096,PROT_READ|PROT_WRITE);g->open=2;memcpy(g->was,(void*)g->at,4096);
  SAY("%c %llx %s %llx\n",r[REG_ERR]&2?'w':'R',(unsigned long long)rip,w,(unsigned long long)*(u64*)(a>g->at+4088?g->at+4088:a));
  r[REG_EFL]|=0x100;if(++steps>maxsteps){SAY("T steps\n");done(6);}}
static void on_trap(int s,siginfo_t*si,void*uc){ucontext_t*c=uc;greg_t*r=c->uc_mcontext.gregs;(void)s;(void)si;
  for(int i=0;i<np;i++)if(P[i].open==2){u8*n=(u8*)P[i].at;
    for(int k=0;k<4096;){if(n[k]==P[i].was[k]){k++;continue;}int e=k,gap=0;for(int j=k;j<4096&&gap<8;j++)if(n[j]!=P[i].was[j]){e=j;gap=0;}else gap++;
      char w[200];where(w,P[i].at+k);SAY("W %s %d ",w,e-k+1);for(int j=k;j<=e&&j<k+64;j++)SAY("%02x",n[j]);SAY("\n");k=e+1;}
    P[i].open=1;mprotect(n,4096,PROT_NONE);}
  r[REG_EFL]&=~0x100ull;}
static void on_ill(int s,siginfo_t*si,void*uc){(void)si;ucontext_t*c=uc;u64 rip=c->uc_mcontext.gregs[REG_RIP];u8*p=(u8*)rip;
  if(s==SIGILL&&p[0]==0x0f&&p[1]==0x0b){SAY("B %llx\n",(unsigned long long)rip);done(8);}
  SAY("I %llx %d\n",(unsigned long long)rip,s);done(9);}
static void on_alrm(int s){(void)s;SAY("T clock\n");done(6);}
#define RA (unsigned long long)__builtin_return_address(0)
void __sanitizer_cov_trace_pc_guard_init(uint32_t*a,uint32_t*b){static uint32_t n;if(a==b||*a)return;for(uint32_t*x=a;x<b;x++)*x=++n;}
void __sanitizer_cov_trace_pc_guard(uint32_t*g){if(L)SAY("E %llx %u\n",RA,*g);}
#define CMP(n,t,k) void __sanitizer_cov_trace_##n(t a,t b){if(L)SAY("C %llx %llx %llx %d %d\n",RA,(unsigned long long)a,(unsigned long long)b,(int)sizeof(t),k);}
CMP(cmp1,uint8_t,0) CMP(cmp2,uint16_t,0) CMP(cmp4,uint32_t,0) CMP(cmp8,uint64_t,0)
CMP(const_cmp1,uint8_t,1) CMP(const_cmp2,uint16_t,1) CMP(const_cmp4,uint32_t,1) CMP(const_cmp8,uint64_t,1)
void __sanitizer_cov_trace_switch(u64 v,u64*c){if(!L)return;SAY("V %llx %llx",RA,(unsigned long long)v);for(u64 i=0;i<c[0]&&i<200;i++)SAY(" %llx",(unsigned long long)c[2+i]);SAY("\n");}
u64 walk_stub(int id,u64*a){return called(STUBS[id].name,a,6);}
static void known(const char*p,u64 v){strcpy(S[ns].path,p);S[ns].off=0;S[ns].size=8;S[ns++].v=v;}
int main(int c,char**v){word=calloc(MAXW,8);FILE*f=fopen(v[1],"r");char l[400],p[120];unsigned long long o,x;int z,n;(void)c;
  L=fopen(v[2],"w");__fsetlocking(L,FSETLOCKING_BYCALLER);      /* the clock may ring in the middle of a line */
  setvbuf(L,0,_IOFBF,1<<20);FILE*keep=L;
  for(int i=0;i<6;i++)arg[i]=0;
  known("vmemmap_base",BASE);known("page_offset_base",MEM);known("phys_base",0);known("physical_mask",(1ull<<52)-1);known("sme_me_mask",0);
  char k[40];
  while(fgets(l,sizeof l,f)){
    char q[20];if(sscanf(l,"arg %d ptr %llx",&n,&x)==2){sprintf(q,"arg%d",n);u64 id=fresh(q);arg[n]=token(id)+x;add(arg[n],q);}
    else if(sscanf(l,"arg %d mem %llx",&n,&x)==2){sprintf(q,"arg%d",n);u64 id=fresh(q);arg[n]=memof(id)+x;object(arg[n]);}
    else if(sscanf(l,"arg %d same %d + %llx",&n,&z,&x)==3)arg[n]=arg[z]+x;
    else if(sscanf(l,"arg %d same %d",&n,&z)==2)arg[n]=arg[z];
    else if(sscanf(l,"arg %d = %llx",&n,&x)==2)arg[n]=x;
    else if(sscanf(l,"set %119s %llx %d @%30[a-z] %llx",p,&o,&z,k,&x)>=4){strcpy(S[ns].path,p);S[ns].off=o;S[ns].size=8;S[ns].how=k[0]=='v'?1:2;S[ns++].v=k[0]=='v'?0:x;}
    else if(sscanf(l,"set %119s %llx %d %llx",p,&o,&z,&x)==4){strcpy(S[ns].path,p);S[ns].off=o;S[ns].size=z;S[ns++].v=x;}
    else if(sscanf(l,"fault %d",&n)==1)bad[nbad++]=n;
    else if(sscanf(l,"ret %119s %d %39s",p,&n,k)==3){strcpy(A[na].name,p);A[na].nth=n;A[na].fresh=!strcmp(k,"new");A[na].v=strtoull(k,0,16);na++;}}
  static u8 alt[1<<17];stack_t ss={.ss_sp=alt,.ss_size=sizeof alt};sigaltstack(&ss,0);
  struct sigaction sa;memset(&sa,0,sizeof sa);sa.sa_flags=SA_SIGINFO|SA_ONSTACK;sigfillset(&sa.sa_mask);
  sa.sa_sigaction=on_segv;sigaction(SIGSEGV,&sa,0);sigaction(SIGBUS,&sa,0);sa.sa_sigaction=on_trap;sigaction(SIGTRAP,&sa,0);
  sa.sa_sigaction=on_ill;sigaction(SIGILL,&sa,0);sigaction(SIGFPE,&sa,0);sigaction(SIGABRT,&sa,0);sa.sa_handler=on_alrm;sa.sa_flags=SA_ONSTACK;sigaction(SIGALRM,&sa,0);{const char*e=getenv("WALK_ALARM");int n=e?atoi(e):1;alarm(n>0?n:1);e=getenv("WALK_STEPS");if(e&&atoi(e)>0)maxsteps=atoi(e);}
  static u8 fx[512] __attribute__((aligned(16)));__asm__ volatile("fninit");__asm__ volatile("fxsave %0":"=m"(fx));for(int i=0;i<256;i++)fx[160+i]=0xd0+(i>>4);__asm__ volatile("fxrstor %0"::"m"(fx));
  L=keep;u64 r=ENTRY(arg[0],arg[1],arg[2],arg[3],arg[4],arg[5]);
  SAY("D %llx\n",(unsigned long long)r);done(0);}
