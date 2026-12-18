// SPDX-License-Identifier: GPL-2.0-only
/* Diagnostic built-in only. A host adapter below tests the identical limb code. */
#ifdef __KERNEL__
#include <linux/init.h>
#include <linux/printk.h>
#include "kf6_bbp128.h"
static struct kf_bbp_output bbp __initdata;
#define INIT __init
#define EARLY __initdata
#else
#define INIT
#define EARLY
#endif
#define RAD 1000000000U
#define N 25
typedef struct { unsigned int limb[N]; } number;
struct calc { number a,b,p,t,l,h; char low[218],high[218],mid[218]; };
static struct calc work EARLY;
static void INIT div_small(number *v, unsigned int d)
{
    unsigned long long r=0;
    int i;
    for (i=N-1;i>=0;--i) {
        r=r*RAD+v->limb[i];
        v->limb[i]=(unsigned int)(r/d);
        r%=d;
    }
}
static int INIT add_sub(number *a,const number *b,int sub)
{
    unsigned int carry=0,i;
    for (i=0;i<N;++i) {
        unsigned int x=a->limb[i],y=b->limb[i]+carry;
        if (sub) {
            carry=x<y;
            a->limb[i]=x+carry*RAD-y;
        } else {
            carry=x+y>=RAD;
            a->limb[i]=x+y-carry*RAD;
        }
    }
    return carry!=0;
}
static int INIT arc(number *dst,unsigned int q)
{
    number *p=&work.p,*t=&work.t;
    unsigned int k,i;
    for (i=0;i<N;i++) { dst->limb[i]=0; p->limb[i]=(i==N-1); }
    div_small(p,q);
    for (k=0;k<256;k++) {
        unsigned int any=0;
        for (i=0;i<N;i++) t->limb[i]=p->limb[i];
        div_small(t,2*k+1);
        for (i=0;i<N;i++) any|=t->limb[i];
        if (!any) return (int)k;
        if (add_sub(dst,t,k&1)) return -1;
        div_small(p,q*q);
    }
    return -1;
}
static int INIT render(const number *a,char *p)
{
    int i,j;
    if (a->limb[N-1]>9) return -1;
    *p++=(char)('0'+a->limb[N-1]);
    for (i=N-2;i>=0;i--) {
        unsigned int k=a->limb[i];
        for (j=8;j>=0;j--) {p[j]=(char)('0'+k%10); k/=10;}
        p+=9;
    }
    *p=0;
    return 0;
}
static int INIT calculate(void)
{
    struct calc *w=&work;
    int n=arc(&w->a,5),m=arc(&w->b,239);
    unsigned int i,r,ck=2166136261U;
    if (n<=0 || m<=0) return -1;
    for (i=0;i<4;i++) if (add_sub(&w->a,&w->a,0)) return -1;
    for (i=0;i<2;i++) if (add_sub(&w->b,&w->b,0)) return -1;
    if (add_sub(&w->a,&w->b,1)) return -1;
    for (i=0;i<N;i++) {
        w->l.limb[i]=w->h.limb[i]=w->a.limb[i];
        w->t.limb[i]=0;
    }
    r=16U*(n+1)+4U*(m+1);
    w->t.limb[0]=r;
    if (add_sub(&w->l,&w->t,1) || add_sub(&w->h,&w->t,0)) return -1;
    if (render(&w->a,w->mid)||render(&w->l,w->low)||render(&w->h,w->high)) return -1;
    for (i=0;i<217;i++) {
        if (i<=129 && w->low[i]!=w->high[i]) return -1;
        ck=(unsigned int)(((unsigned long long)(ck^(unsigned char)w->mid[i]))*16777619U);
    }
#ifdef __KERNEL__
    if (kf_bbp(&bbp,256U) || bbp.bound!=8*bbp.terms+9 ||
        bbp.terms!=180 || bbp.digits[217]) return -1;
    for (i=0;i<=129;i++)
        if (bbp.digits[i]!=(unsigned char)w->mid[i]) return -1;
    pr_info("KF6_BBP terms=%u units=%u value=%s\n",bbp.terms,bbp.bound,bbp.digits);
    pr_info("KF6_MACHIN n5=%d n239=%d units=%u fnv=%08x value=%s\n",n,m,r,ck,w->mid);
    pr_info("KF6_MACHIN_DONE\n");
#else
    extern int host_emit(int,int,unsigned int,unsigned int,const char *);
    return host_emit(n,m,r,ck,w->mid);
#endif
    return 0;
}
#ifdef __KERNEL__
late_initcall(calculate);
#else
int main(void) { return calculate()!=0; }
#endif
