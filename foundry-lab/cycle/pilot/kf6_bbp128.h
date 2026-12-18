/* SPDX-License-Identifier: GPL-2.0-only */
struct kf_bbp_output {
    unsigned int acc[25], power[25], term[25];
    unsigned int terms, bound;
    unsigned char digits[218];
};
extern int kf_bbp(struct kf_bbp_output *, unsigned int);
