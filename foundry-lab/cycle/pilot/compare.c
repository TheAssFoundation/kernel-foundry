// SPDX-License-Identifier: GPL-2.0-only
#include <stdio.h>
#include <stdint.h>
#include <limits.h>
#include <stdlib.h>
typedef uint16_t u16;
typedef uint8_t u8;
extern u16 crc16(u16,const u8*,size_t);
extern u8 crc7_be(u8,const u8*,size_t);
extern u16 stock_crc16(u16,const u8*,size_t);
extern u8 stock_crc7_be(u8,const u8*,size_t);
extern uint64_t int_pow(uint64_t,uint32_t);
extern uint64_t int_sqrt(uint64_t);
extern int32_t num_digits(int32_t);
#define TEST(x) do { if (!(x)){ fprintf(stderr, "Mismatch line %d input %u\n",__LINE__,i);return 1;} } while (0)
int main(int argc,char **argv) {
    unsigned i=0;
    int width=argc==2?atoi(argv[1]):0;
    TEST(num_digits(INT_MIN)==width);
    TEST(crc16(0xabcd,NULL,0)==0xabcd && crc7_be(255,NULL,0)==255);
    const int32_t bounds[]={INT_MIN+1,-100,-10,-9,-1,0,9,10,100,INT_MAX};
    for(i=0;i<sizeof bounds/sizeof bounds[0];i++){
        char text[16];
        TEST(num_digits(bounds[i])==snprintf(text,sizeof text,"%d",bounds[i]));
    }
    const u8 known[]="123456789";
    TEST(crc16(0,known,9)==0xbb3d && crc7_be(0,known,9)==0xea);
    uint64_t n=1;
    for (i=0;i<65536;i++) {
        n=n*6364136223846793005ULL+1442695040888963407ULL;
        uint64_t root=int_sqrt(n),power=1;
        TEST(root<=0xffffffff && root*root<=n && (root==0xffffffff || (root+1)*(root+1)>n));
        for(unsigned j=0;j<(i&63);j++) power*=n;
        TEST(int_pow(n,i&63)==power);
        int32_t x=(int32_t)n;
        char tmp[16];
        if(x!=INT_MIN) TEST(num_digits(x)==snprintf(tmp,sizeof(tmp),"%d",x));
        u8 msg[17];
        for(unsigned j=0;j<17;j++)msg[j]=(n>>((j%8)*8))^j;
        TEST(crc16(i,msg+1,i%17)==stock_crc16(i,msg+1,i%17));
        TEST(crc7_be(i,msg+1,i%17)==stock_crc7_be(i,msg+1,i%17));
        unsigned first=i>>8;
        u8 b=i;
        TEST(crc7_be(first,&b,1)==stock_crc7_be(first,&b,1));
        for(unsigned k=0;k<256;k++) {
            u8 a=k;
            TEST(crc16(i,&a,1)==stock_crc16(i,&a,1));
        }
    }
    printf("PASS width=%d math=65536 crc16_single=16777216 crc7_single=65536 buffers=65536\n",width);
}
