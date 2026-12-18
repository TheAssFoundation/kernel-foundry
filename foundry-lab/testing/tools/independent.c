// SPDX-License-Identifier: GPL-2.0-only
// Same stream as lab/compare.c. Independent decimal formatting for every signed input.
// "Success" means the observed mismatch classification was reproduced, never promotion.
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef unsigned long long U;
typedef unsigned int W;
extern U original_int_pow(U,W),int_pow(U,W),fix_pow(U,W);
extern unsigned long original_int_sqrt(unsigned long),int_sqrt(unsigned long),fix_sqrt(unsigned long);
extern int original_num_digits(int),num_digits(int),fix_digits(int);
static U rng=0x2b992ddfa23249d6ULL;
static U draw(void){
 rng^=rng>>12; rng^=rng<<25; rng^=rng>>27;
 return rng*2685821657736338717ULL;
}
static U power(U x,W y){
 U answer=1;
 for (W b=1U<<31;b;b>>=1){
   answer=(U)((__uint128_t)answer*answer);
   if(y&b) answer=(U)((__uint128_t)answer*x);
 }
 return answer;
}
static U root(U x){
 U lo=0,hi=1ULL<<32;
 while(hi-lo>1){
   U m=(hi+lo)/2;
   if(m<=x/m)lo=m;else hi=m;
 }
 return lo;
}
static unsigned seen, edge, gaps[3][3], disagree, unexpected;
static void probe(U x,W y){
 int n=(int)(W)x;
 int d=snprintf(NULL,0,"%d",n);
 U p=power(x,y),r=root(x);
 U a[3][3]={{original_int_pow(x,y),original_int_sqrt(x),original_num_digits(n)},
            {int_pow(x,y),int_sqrt(x),num_digits(n)},
            {fix_pow(x,y),fix_sqrt(x),fix_digits(n)}};
 U truth[]={p,r,(U)d};
 seen++;
 if(n==INT32_MIN)edge++;
 for(unsigned j=0;j<3;j++){
   if(a[0][j]!=a[1][j])disagree++;
   for(unsigned i=0;i<3;i++){
      if(a[i][j]!=truth[j])gaps[i][j]++;
      U expected = i<2 && j==2 && n==INT32_MIN ? 2 : truth[j];
      if(a[i][j]!=expected && unexpected++<12)
        fprintf(stderr,"case=%u x=%llu exp=%u arm=%u symbol=%u expected=%llu got=%llu\n",seen,x,y,i,j,expected,a[i][j]);
   }
 }
}
int main(void){
 const U e[]={0,1,2,3,4,7,8,9,15,16,17,UINT32_MAX-1,UINT32_MAX,1ULL<<32,(1ULL<<32)+1,(1ULL<<63)-1,1ULL<<63,(1ULL<<63)+1,UINT64_MAX-1,UINT64_MAX,INT32_MAX,1U<<31,(1U<<31)+1};
 const unsigned k=sizeof e/sizeof *e;
 for(unsigned i=0;i<k;i++)for(unsigned j=0;j<k;j++)probe(e[i],(W)e[j]);
 for(U i=0;i<65536;i++){
   probe(i,i&63); U s=(W)draw(); s*=s;
   probe(s-1,0);probe(s,1);probe(s+1,UINT32_MAX);(void)draw();if(i%2)(void)draw();
 }
 for(unsigned i=0;i<1000000;i++){U x=draw();probe(x,(W)draw());}
 printf("{\"cases_per_symbol\":%u,\"INT_MIN_occurrences\":%u,\"C_parity_disagreements\":%u,\"unexpected\":%u,\n",seen,edge,disagree,unexpected);
 printf("\"INT_MIN_width_C_parity_corrected_decimal\":[%d,%d,%d,%d],\n",original_num_digits(INT32_MIN),num_digits(INT32_MIN),fix_digits(INT32_MIN),snprintf(NULL,0,"%d",INT32_MIN));
 printf("\"math_mismatches_pow_sqrt_digits\":{");
 const char *arms[]={"C","parity","corrected"};
 for(unsigned i=0;i<3;i++)printf("%s\"%s\":[%u,%u,%u]",i?",":"",arms[i],gaps[i][0],gaps[i][1],gaps[i][2]);
 puts("}}");
 return seen!=1262673||edge<23||disagree||unexpected;
}
