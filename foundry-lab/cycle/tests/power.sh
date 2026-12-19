#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Compare the corrected loop and the parity implementation with pinned Linux C.
# Optional second argument is a trusted check-{candidate,corrected} parent from Kbuild.
set -euo pipefail
file="$(realpath "${1:?Supply the Linux 7.3.8 tree}")/lib/math/int_pow.c"
pilot=$(cd "$(dirname "$0")/../pilot" && pwd -P)
objects=${2:+$(realpath "$2")}
reference=${3:+$(realpath "$3")}
test "$(sha256sum < "$file" | cut -d' ' -f1)" = 10275c5f460e7d053a46b1847d5bf4dc9ee01d2dd74bbff8b2d3e01197b668f3
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
cd "$tmp"
printf '#include <stdint.h>\ntypedef uint64_t u64;\n' > stock.c
sed -n '/^u64 int_pow(/,/^}/p' "$file" >> stock.c
if [[ -n "$reference" ]]; then
    # Optional third argument is lib/math/int_pow.o from the reference build.
    # Rename the local copy's symbol to avoid colliding with the Rust export.
    test -n "$objects"
    test "$(nm -u "$reference" | awk '{print $NF}')" = __x86_return_thunk
    objcopy --redefine-sym int_pow=stock_int_pow --redefine-sym __pfx_int_pow=__pfx_stock_int_pow "$reference" stock.o
    objcopy -O binary --only-section=.text "$reference" before.bin
    objcopy -O binary --only-section=.text stock.o after.bin
    cmp before.bin after.bin
    sha256sum "$reference"
else
    gcc -Werror -Wall -O2 -Dint_pow=stock_int_pow -c stock.c
fi
cat > compare.c <<'C'
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <limits.h>
_Static_assert(UINT_MAX == UINT32_MAX, "32-bit unsigned int required");
extern uint64_t stock_int_pow(uint64_t, unsigned int);
extern uint64_t int_pow(uint64_t, uint32_t);
static uint64_t checks;
static void check(uint64_t x, uint32_t n) {
    uint64_t stock = stock_int_pow(x, n), rust = int_pow(x, n);
    // Independent left-to-right multiplication, reducing to 64 bits after each step.
    uint64_t expected = 1;
    for (uint32_t bit = 1u << 31; bit; bit >>= 1) {
        expected = (uint64_t)((__uint128_t)expected * expected);
        if (n & bit) expected = (uint64_t)((__uint128_t)expected * x);
    }
    if (rust != stock || rust != expected) {
        fprintf(stderr, "base=%" PRIu64 " exp=%" PRIu32 " C=%" PRIu64 " Rust=%" PRIu64
                        " expected=%" PRIu64 "\n", x, n, stock, rust, expected);
        exit(1);
    }
    ++checks;
}
int main(void) {
    const uint64_t bases[] = {0, 1, 2, 3, UINT32_MAX, 1ULL<<32, (1ULL<<63)-1,
                              1ULL<<63, (1ULL<<63)+1, UINT64_MAX-1, UINT64_MAX};
    for (unsigned i=0; i<sizeof bases / sizeof *bases; ++i) {
        check(bases[i], UINT32_MAX);
        for (unsigned j=0; j<32; ++j) {
            uint32_t b = 1u << j;
            check(bases[i], b-1);
            check(bases[i], b);
            check(bases[i], b+1);
        }
    }
    for (uint32_t x=0; x<65536; ++x)
        for (uint32_t n=0; n<64; ++n) check(x, n);
    uint64_t state=17;
    for (unsigned i=0; i<2000000; ++i) {
        state = state * UINT64_C(6364136223846793005) + 1;
        uint64_t x = state;
        state = state * UINT64_C(6364136223846793005) + 1;
        check(x ^ (x >> 32), state >> 32);
    }
    printf("PASS int_pow %" PRIu64 " inputs against Linux C and left-to-right reference\n", checks);
}
C
for arm in candidate corrected; do
    if [[ -n "$objects" ]]; then
        obj="$objects/check-$arm/foundry_math.o"
        test "$(nm -u "$obj" | awk '{print $NF}')" = __x86_return_thunk
        # Resolve the sole kernel import in this userspace executable only.
        # Leave the audited object and its kernel return paths untouched.
        printf 'void __x86_return_thunk(void) {}\n' > host-return.c
        gcc -Wall -Werror -O2 -no-pie compare.c stock.o "$obj" host-return.c -o check
        sha256sum "$obj"
    else
        src=$pilot/corrected.rs
        if [[ $arm == candidate ]]; then src=$pilot/foundry/candidate.rs; fi
        "${RUSTC:-rustc}" --edition=2021 --crate-type=rlib --emit=obj -Copt-level=s -Cpanic=abort \
            -Coverflow-checks=y -Wunreachable-pub -Dwarnings "$src" -o math.o
        gcc -Wall -Werror -O2 compare.c stock.o math.o -o check
    fi
    printf '%s ' "$arm"
    timeout 90 ./check
done
