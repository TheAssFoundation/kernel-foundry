// SPDX-License-Identifier: GPL-2.0-only
/* x86-64 Linux, no libc. There is deliberately no reboot syscall. */
#define D 217
static unsigned char term[D],sum[D];
static char line[384]; static unsigned pos;
static long call(long nr,long a,long b,long c) {
    __asm__ volatile("syscall":"+a"(nr):"D"(a),"S"(b),"d"(c):"memory","rcx","r11","cc");
    return nr;
}
static void put(const char *s) {while(*s) line[pos++]=*s++;}
static void out(unsigned v) {
    char b[12]; unsigned i=0;
    do {b[i++]='0'+(v%10);v/=10;}while(v);
    while(i)line[pos++]=b[--i];
}
static int run(void) {
    unsigned i,k,v=0,carry,den,hash=0;
    term[0]=2;
    for(k=0;k<800;k++) {
        carry=0;
        for(i=D;i--;) {
            v=carry+term[i]+sum[i];
            sum[i]=v%10; carry=v/10;
        }
        if(carry)return 1;
        for(i=D;i--;) {
            v=carry+term[i]*(k+1);
            term[i]=v%10; carry=v/10;
        }
        den=2*k+3;
        unsigned nz=0;
        for(i=0;i<D;i++) {
            v=carry*10+term[i];
            term[i]=v/den; carry=v%den; nz|=term[i];
        }
        if(!nz) break;
    }
    if(k>=800)return 2;
    long pid=call(39,0,0,0);
    if (pid<=0) return 3;
    put("KF6_EULER pid="); out(pid); put(" terms=");out(k+1);
    put(" units=");out(2*(k+1)+4); put(" value=");
    for(i=0;i<D;i++){line[pos++]='0'+sum[i]; hash=(hash*31+sum[i])%1000003;}
    put(" checksum=");out(hash);put("\nKF6_EULER_DONE\n");
    unsigned start=0;
    while(start<pos) {
        long n=call(1,1,(long)&line[start],pos-start);
        if(n==-4)continue;
        if(n<=0)return 4;
        start+=(unsigned)n;
    }
    return 0;
}
__attribute__((used,noreturn)) void enter(void) {
    int code=run();
    call(60,code,0,0);
    __builtin_unreachable();
}
__asm__(".global _start\n_start:\n andq $-16,%rsp\n call enter\n ud2\n");
