/* SPDX-License-Identifier: GPL-2.0-only */
#include <linux/crc16.h>
#include <linux/crc7.h>
static int __init check_foundry_crc(void)
{
	static const u8 msg[] = "123456789";
	unsigned int i;
	if (crc16(0, msg, 9) != 0xbb3d || crc7_be(0, msg, 9) != 0xea ||
	    crc16(0xbeef, NULL, 0) != 0xbeef || crc7_be(0x81, NULL, 0) != 0x81)
		return -1;
	for (i = 0; i < 65536; ++i) {
		u8 buf[2] = { (i * 53u + (i >> 8) * 17u + 0x5au) & 0xff,
			      (i * 37u + 11u) & 0xff };
		u16 c = i;
		u8 d = i >> 8;
		int j, b;
		for (j = 0; j < 2; j++) {
			c ^= buf[j];
			d ^= buf[j];
			for (b = 0; b < 8; b++) {
				c = c & 1 ? (c >> 1) ^ 0xa001 : c >> 1;
				d = d & 128 ? (d << 1) ^ 0x12 : d << 1;
			}
		}
		if (c != crc16(i, buf, 2) || d != crc7_be(i >> 8, buf, 2))
			return -1;
	}
	pr_info("KF CRC16=65536 CRC7_BE=65536 CHECK=bb3d,ea PASS\n");
	return 0;
}
