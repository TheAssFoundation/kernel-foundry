// SPDX-License-Identifier: GPL-2.0-only
// Identical test-only initcall in both guests; do not ship it in a kernel.
#include <linux/init.h>
#include <linux/math.h>
#include <linux/ktime.h>
#include <linux/printk.h>
#include <asm/misc.h>
#include "foundry_vectors.h"
#include "crc_probe.h"

static int __init foundry_probe(void)
{
	u64 x = 0, i = 0, j, expected;
	unsigned long root;

	if (check_upstream_vectors() || check_foundry_crc())
		goto failed;
	for (i = 0; i < 65536; i++) {
		int n, digits;
		unsigned int magnitude;

		if (i < 4)
			x = i == 3 ? ~0ULL : i;
		else
			x = x * 6364136223846793005ULL + 1442695040888963407ULL;
		expected = 1;
		for (j = 0; j < (i & 63); j++)
			expected *= x;
		if (int_pow(x, i & 63) != expected)
			goto failed;
		root = int_sqrt(x);
		/* Bound before multiplying, including floor(sqrt(U64_MAX)). */
		if (root > 0xffffffffUL || root * root > x ||
		    (root != 0xffffffffUL && (root + 1) * (root + 1) <= x))
			goto failed;
		n = i == 4 ? (-2147483647 - 1) : (int)x;
		magnitude = n < 0 ? 0U - (unsigned int)n : (unsigned int)n;
		digits = 1 + (n < 0);
		/* The host checks the INT_MIN width separately for each image. */
		if (magnitude == 0x80000000U) {
			int width = num_digits(n);
			if (width != 2 && width != 11)
				goto failed;
			continue;
		}
		while ((magnitude /= 10))
			digits++;
		if (num_digits(n) != digits)
			goto failed;
	}
	/* Identical timed calls in every arm. Keep the oracle outside the timer. */
	{
		u64 acc = 0, start, elapsed;
		x = 0x5a32419bULL;
		start = ktime_get_ns();
		for (i = 0; i < 262144; ++i) {
			x = x * 6364136223846793005ULL + 1442695040888963407ULL;
			acc += int_pow(x, i & 63);
			acc ^= int_sqrt(x);
			acc += num_digits((int)(x & 0x7fffffff));
		}
		elapsed = ktime_get_ns() - start;
		pr_info("FOUNDRY_TIMING calls=786432 digest=%016llx ns=%llu width=%d\n",
			acc, elapsed, num_digits(-2147483647 - 1));
	}
	pr_info("FOUNDRY: int_pow=65536 int_sqrt=65536 num_digits=65536 upstream_vectors=30 PASS\n");
	return 0;
failed:
	pr_err("FOUNDRY: FAIL index=%llu\n", i);
	return -1;
}
late_initcall(foundry_probe);
