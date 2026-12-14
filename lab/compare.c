// SPDX-License-Identifier: GPL-2.0-only
// Compare the exact Kbuild bodies (renamed with objcopy) and rustc object.
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

typedef unsigned long long u64;
typedef unsigned int u32;
extern u64 int_pow(u64, u32), original_int_pow(u64, u32);
extern unsigned long int_sqrt(unsigned long), original_int_sqrt(unsigned long);
extern int num_digits(int), original_num_digits(int);

static u64 state = 0x2b992ddfa23249d6ULL;
static u64 next(void)
{
	state ^= state >> 12;
	state ^= state << 25;
	state ^= state >> 27;
	return state * 2685821657736338717ULL;
}

static unsigned cases;
static void check(u64 x, u32 exp)
{
	// Independent MSB-first modular exponentiation, not a copy of Linux.
	u64 expect = 1;
	for (u32 bit = 1U << 31; bit; bit >>= 1) {
		expect *= expect;
		if (exp & bit)
			expect *= x;
	}
	u64 a = original_int_pow(x, exp), b = int_pow(x, exp);
	u64 r = original_int_sqrt(x), s = int_sqrt(x);
	int n = (int)x, d = num_digits(n), original = original_num_digits(n);
	int digits = 1 + (n < 0);
	u32 magnitude = n < 0 ? 0U - (u32)n : (u32)n;
	/* Linux wraps -INT_MIN to a negative value and exits its loop at 2. */
	if (n != INT32_MIN)
		while ((magnitude /= 10))
			digits++;
	if (d != original || d != digits) {
		fprintf(stderr, "num_digits(%d): C=%d Rust=%d expected=%d\n", n, original, d, digits);
		exit(1);
	}
	if (a != b || b != expect || r != s || s > UINT32_MAX ||
	    s * s > x || (s < UINT32_MAX && (s + 1) * (s + 1) <= x)) {
		fprintf(stderr, "mismatch x=%llu exp=%u C=%llu,%llu Rust=%llu,%llu expected pow=%llu\n",
			x, exp, a, r, b, s, expect);
		exit(1);
	}
	cases++;
}

enum { N = 65536, ROUNDS = 21 };
static u64 words[N];
static u32 exponents[N];
static volatile u64 sink;

static int64_t now(void)
{
	struct timespec t;
	if (clock_gettime(CLOCK_THREAD_CPUTIME_ID, &t)) {
		perror("thread CPU clock");
		exit(1);
	}
	return (int64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}

// Both sides pay the same indirect call and input traversal costs.
__attribute__((noinline, noclone))
static int64_t measure(u64 (*power)(u64, u32), unsigned long (*root)(unsigned long),
		       int (*digits)(int))
{
	u64 sum = 0;
	int64_t start = now();
	if (power) {
		for (int i = 0; i < N; i++)
			sum += power(words[i], exponents[i]);
	} else if (root) {
		for (int i = 0; i < N; i++)
			sum += root(words[i]);
	} else {
		for (int i = 0; i < N; i++)
			sum += digits((int)words[i]);
	}
	sink = sum;
	return now() - start;
}

int main(void)
{
	const u64 edges[] = {0,1,2,3,4,7,8,9,15,16,17,UINT32_MAX-1,
		UINT32_MAX,1ULL<<32,(1ULL<<32)+1,(1ULL<<63)-1,1ULL<<63,
		(1ULL<<63)+1,UINT64_MAX-1,UINT64_MAX,INT32_MAX,1U<<31,(1U<<31)+1};
	for (size_t i = 0; i < sizeof edges / sizeof edges[0]; i++)
		for (size_t j = 0; j < sizeof edges / sizeof edges[0]; j++)
			check(edges[i], (u32)edges[j]);
	for (u64 i = 0; i < N; i++) {
		check(i, i & 63);
		u64 root = (u32)next(), square = root * root;
		check(square - 1, 0);
		check(square, 1);
		check(square + 1, UINT32_MAX);
		words[i] = next();
		exponents[i] = i % 2 ? next() : (i >> 1) & 63;
	}
	for (int i = 0; i < 1000000; i++) {
		u64 base = next();
		check(base, (u32)next());
	}
	printf("{\"cases_per_symbol\":%u,\"calls_per_sample\":%d,\"pairs_ns\":{", cases, N);
	const char *names[] = {"int_pow", "int_sqrt", "num_digits"};
	for (int method = 0; method < 3; method++) {
		printf("%s\"%s\":[", method ? "," : "", names[method]);
		for (int i = -2; i < ROUNDS; i++) {
			int64_t times[2];
			u64 sums[2];
			for (int j = 0; j < 2; j++) {
				int rust = (i + j) & 1;
				times[rust] = measure(
					method == 0 ? (rust ? int_pow : original_int_pow) : NULL,
					method == 1 ? (rust ? int_sqrt : original_int_sqrt) : NULL,
					method == 2 ? (rust ? num_digits : original_num_digits) : NULL);
				sums[rust] = sink;
			}
			if (sums[0] != sums[1])
				return 1;
			if (i >= 0)
				printf("%s[%" PRId64 ",%" PRId64 "]", i ? "," : "", times[0], times[1]);
		}
		putchar(']');
	}
	puts("}}");
	return 0;
}
