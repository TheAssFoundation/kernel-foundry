#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Host differential. Extract the upstream 64-bit function, supply x86-64 __fls.
set -euo pipefail
linux=$(realpath "${1:?Supply a clean Linux 7.3.8 source tree}")
pilot=$(cd "$(dirname "$0")/../pilot"; pwd -P)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
cd "$tmp"
test "$(sha256sum "$linux/lib/math/int_sqrt.c" | cut -d' ' -f1)" = a51e271e78ec485015762a62838c2919a050b1fceb9cf6d0e306558ab97ff846
cat > control.c <<'C'
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
_Static_assert(sizeof(unsigned long)==8, "requires 64-bit unsigned long");
#define __fls(n) (63u-(unsigned)__builtin_clzl(n))
#define int_sqrt c_sqrt
C
sed -n '/^unsigned long int_sqrt(unsigned long x)/,/^}/p' "$linux/lib/math/int_sqrt.c" >> control.c
cat >> control.c <<'C'
#undef int_sqrt
extern uint64_t int_sqrt(uint64_t);
static unsigned long count;
static void check(uint64_t x) {
    uint64_t c=c_sqrt(x), r=int_sqrt(x);
    unsigned __int128 wide=r;
    if (c!=r || wide*wide>x || (wide+1)*(wide+1)<=x) {
        fprintf(stderr,"x=%lu C=%lu Rust=%lu\n",x,c,r);
        exit(1);
    }
    ++count;
}
static void around(uint64_t x) {
    if(x) check(x-1);
    check(x);
    if(x!=UINT64_MAX) check(x+1);
}
int main(void) {
    for(uint64_t i=0;i<(1ULL<<24);i++) check(i);
    for(unsigned i=0;i<64;i++) around(1ULL<<i);
    for(uint64_t i=0;i<(1ULL<<20);i++) {
        uint64_t r=i*4096+4095;
        around(r*r);
    }
    around(UINT64_MAX);
    uint64_t s=1;
    for(unsigned i=0;i<40000000;i++) {
        s=s*6364136223846793005ULL+1442695040888963407ULL;
        check(s);
    }
    printf("PASS %lu inputs against Linux C and the floor inequality\n",count);
}
C
for arm in foundry/candidate corrected; do
    "${RUSTC:-rustc}" --edition=2021 --crate-type=rlib --emit=obj -Copt-level=s -Cpanic=abort \
        -Coverflow-checks=y -Wunreachable-pub -Dwarnings "$pilot/$arm.rs" -o math.o
    gcc -std=gnu11 -Wall -Wextra -Werror -O2 control.c math.o -o check
    printf '%s ' "$arm"
    ./check
done
