// SPDX-License-Identifier: GPL-2.0-only
#include <linux/types.h>
#include <linux/init.h>
#include <linux/printk.h>
#include <linux/sched.h>
#include <linux/reboot.h>
extern const u64 kf_v0[]; extern u64 r_0(u64) __asm__("jiffies64_to_msecs"); extern u64 c_0(u64) __asm__("kc_jiffies64_to_msecs");
extern const u64 kf_v1[]; extern u64 r_1(u64) __asm__("jiffies64_to_nsecs"); extern u64 c_1(u64) __asm__("kc_jiffies64_to_nsecs");
extern const u64 kf_v2[]; extern u64 r_2(u64) __asm__("clock_t_to_jiffies"); extern u64 c_2(u64) __asm__("kc_clock_t_to_jiffies");
extern const u64 kf_v3[]; extern s64 r_3(u64) __asm__("jiffies_to_clock_t"); extern s64 c_3(u64) __asm__("kc_jiffies_to_clock_t");
extern const u64 kf_v4[]; extern u64 r_4(u64) __asm__("jiffies_64_to_clock_t"); extern u64 c_4(u64) __asm__("kc_jiffies_64_to_clock_t");
extern const u64 kf_v5[]; extern s64 r_5(u32, u32, u32, u32, u32, u32) __asm__("mktime64"); extern s64 c_5(u32, u32, u32, u32, u32, u32) __asm__("kc_mktime64");
extern const u64 kf_v6[]; extern u64 r_6(u32) __asm__("__msecs_to_jiffies"); extern u64 c_6(u32) __asm__("kc___msecs_to_jiffies");
extern const u64 kf_v7[]; extern u64 r_7(u64) __asm__("int_sqrt"); extern u64 c_7(u64) __asm__("kc_int_sqrt");
extern const u64 kf_v8[]; extern u64 r_8(u64) __asm__("nsecs_to_jiffies64"); extern u64 c_8(u64) __asm__("kc_nsecs_to_jiffies64");
extern const u64 kf_v9[]; extern u64 r_9(u64) __asm__("nsec_to_clock_t"); extern u64 c_9(u64) __asm__("kc_nsec_to_clock_t");
extern const u64 kf_v10[]; extern u64 r_10(u64, u64, u64, u32) __asm__("calc_load_n"); extern u64 c_10(u64, u64, u64, u32) __asm__("kc_calc_load_n");
extern const u64 kf_v11[]; extern u64 r_11(u64, u32) __asm__("int_pow"); extern u64 c_11(u64, u32) __asm__("kc_int_pow");
extern const u64 kf_v12[]; extern u64 r_12(u64, u64) __asm__("to_ratio"); extern u64 c_12(u64, u64) __asm__("kc_to_ratio");
extern const u64 kf_v13[]; extern u64 r_13(u32) __asm__("__usecs_to_jiffies"); extern u64 c_13(u32) __asm__("kc___usecs_to_jiffies");
extern const u64 kf_v14[]; extern s64 r_14(s64, s64) __asm__("ktime_add_safe"); extern s64 c_14(s64, s64) __asm__("kc_ktime_add_safe");
extern const u64 kf_v15[]; extern u64 r_15(u64, u32) __asm__("ZSTD_estimateDDictSize"); extern u64 c_15(u64, u32) __asm__("kc_ZSTD_estimateDDictSize");
extern const u64 kf_v16[]; extern u64 r_16(u64, u64) __asm__("ZSTD_decodingBufferSize_min"); extern u64 c_16(u64, u64) __asm__("kc_ZSTD_decodingBufferSize_min");
extern const u64 kf_v17[]; extern u32 r_17(u8, s32, u32) __asm__("inat_get_group_attribute"); extern u32 c_17(u8, s32, u32) __asm__("kc_inat_get_group_attribute");
extern const u64 kf_v18[]; extern u8 r_18(u32) __asm__("_bin2bcd"); extern u8 c_18(u32) __asm__("kc__bin2bcd");
extern const u64 kf_v19[]; extern u32 r_19(u8) __asm__("_bcd2bin"); extern u32 c_19(u8) __asm__("kc__bcd2bin");
extern const u64 kf_v20[]; extern u64 r_20(s32, u32, u32) __asm__("encode_dr7"); extern u64 c_20(s32, u32, u32) __asm__("kc_encode_dr7");
extern const u64 kf_v21[]; extern u32 r_21(u32) __asm__("x86_family"); extern u32 c_21(u32) __asm__("kc_x86_family");
extern const u64 kf_v22[]; extern u32 r_22(u32) __asm__("apic_flat_calc_apicid"); extern u32 c_22(u32) __asm__("kc_apic_flat_calc_apicid");
extern const u64 kf_v23[]; extern u32 r_23(u32) __asm__("round_pipe_size"); extern u32 c_23(u32) __asm__("kc_round_pipe_size");
extern const u64 kf_v24[]; extern s32 r_24(u8) __asm__("hex_to_bin"); extern s32 c_24(u8) __asm__("kc_hex_to_bin");
extern const u64 kf_v25[]; extern u32 r_25(u32) __asm__("x86_stepping"); extern u32 c_25(u32) __asm__("kc_x86_stepping");
extern const u64 kf_v26[]; extern s32 r_26(s32) __asm__("common_branch_type"); extern s32 c_26(s32) __asm__("kc_common_branch_type");
extern const u64 kf_v27[]; extern s32 r_27(s32) __asm__("num_digits"); extern s32 c_27(s32) __asm__("kc_num_digits");
extern const u64 kf_v28[]; extern u32 r_28(u32, u64) __asm__("__kfifo_max_r"); extern u32 c_28(u32, u64) __asm__("kc___kfifo_max_r");
extern const u64 kf_v29[]; extern s32 r_29(s32) __asm__("xfeature_size"); extern s32 c_29(s32) __asm__("kc_xfeature_size");
extern const u64 kf_v30[]; extern u32 r_30(u8, u8) __asm__("inat_get_xop_attribute"); extern u32 c_30(u8, u8) __asm__("kc_inat_get_xop_attribute");
extern const u64 kf_v31[]; extern u8 r_31(u32) __asm__("fs_ftype_to_dtype"); extern u8 c_31(u32) __asm__("kc_fs_ftype_to_dtype");
extern const u64 kf_v32[]; extern u8 r_32(u16) __asm__("fs_umode_to_ftype"); extern u8 c_32(u16) __asm__("kc_fs_umode_to_ftype");
extern const u64 kf_v33[]; extern u8 r_33(u32) __asm__("tty_get_char_size"); extern u8 c_33(u32) __asm__("kc_tty_get_char_size");
extern const u64 kf_v34[]; extern s32 r_34(u64) __asm__("perf_reg_validate"); extern s32 c_34(u64) __asm__("kc_perf_reg_validate");
extern const u64 kf_v35[]; extern u64 r_35(u64, u64, u64, u64) __asm__("memblock_addrs_overlap"); extern u64 c_35(u64, u64, u64, u64) __asm__("kc_memblock_addrs_overlap");
extern const u64 kf_v36[]; extern bool r_36(s32) __asm__("uart_iotype_mmio"); extern bool c_36(s32) __asm__("kc_uart_iotype_mmio");
extern const u64 kf_v37[]; extern bool r_37(u32) __asm__("device_link_flag_is_sync_state_only"); extern bool c_37(u32) __asm__("kc_device_link_flag_is_sync_state_only");
extern const u64 kf_v38[]; extern bool r_38(u64) __asm__("fault_in_kernel_space"); extern bool c_38(u64) __asm__("kc_fault_in_kernel_space");
extern const u64 kf_v39[]; extern bool r_39(s32) __asm__("uart_iotype_io"); extern bool c_39(s32) __asm__("kc_uart_iotype_io");
extern const u64 kf_v40[]; extern u32 r_40(u64) __asm__("FSE_isError"); extern u32 c_40(u64) __asm__("kc_FSE_isError");
extern const u64 kf_v41[]; extern u32 r_41(u64) __asm__("HUF_isError"); extern u32 c_41(u64) __asm__("kc_HUF_isError");
extern const u64 kf_v42[]; extern u32 r_42(u64) __asm__("ZSTD_isError"); extern u32 c_42(u64) __asm__("kc_ZSTD_isError");
extern const u64 kf_v43[]; extern u32 r_43(u64) __asm__("ZSTD_getErrorCode"); extern u32 c_43(u64) __asm__("kc_ZSTD_getErrorCode");
static int __init kf_probe(void)
{
	u32 i, bad, total = 0, cases = 0;
	bad = 0; for (i = 0; i < 4438; i++) { const u64 *v = kf_v0 + 7 * i; u64 w = (u64)r_0((u64)v[0]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_0((u64)v[0]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: jiffies64_to_msecs %u/4438 same\n", 4438 - bad); total += bad; cases += 4438; cond_resched();
	bad = 0; for (i = 0; i < 4439; i++) { const u64 *v = kf_v1 + 7 * i; u64 w = (u64)r_1((u64)v[0]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_1((u64)v[0]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: jiffies64_to_nsecs %u/4439 same\n", 4439 - bad); total += bad; cases += 4439; cond_resched();
	bad = 0; for (i = 0; i < 4439; i++) { const u64 *v = kf_v2 + 7 * i; u64 w = (u64)r_2((u64)v[0]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_2((u64)v[0]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: clock_t_to_jiffies %u/4439 same\n", 4439 - bad); total += bad; cases += 4439; cond_resched();
	bad = 0; for (i = 0; i < 4450; i++) { const u64 *v = kf_v3 + 7 * i; u64 w = (u64)r_3((u64)v[0]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_3((u64)v[0]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: jiffies_to_clock_t %u/4450 same\n", 4450 - bad); total += bad; cases += 4450; cond_resched();
	bad = 0; for (i = 0; i < 4433; i++) { const u64 *v = kf_v4 + 7 * i; u64 w = (u64)r_4((u64)v[0]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_4((u64)v[0]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: jiffies_64_to_clock_t %u/4433 same\n", 4433 - bad); total += bad; cases += 4433; cond_resched();
	bad = 0; for (i = 0; i < 4500; i++) { const u64 *v = kf_v5 + 7 * i; u64 w = (u64)r_5((u32)v[0], (u32)v[1], (u32)v[2], (u32)v[3], (u32)v[4], (u32)v[5]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_5((u32)v[0], (u32)v[1], (u32)v[2], (u32)v[3], (u32)v[4], (u32)v[5]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: mktime64 %u/4500 same\n", 4500 - bad); total += bad; cases += 4500; cond_resched();
	bad = 0; for (i = 0; i < 4360; i++) { const u64 *v = kf_v6 + 7 * i; u64 w = (u64)r_6((u32)v[0]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_6((u32)v[0]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: __msecs_to_jiffies %u/4360 same\n", 4360 - bad); total += bad; cases += 4360; cond_resched();
	bad = 0; for (i = 0; i < 4449; i++) { const u64 *v = kf_v7 + 7 * i; u64 w = (u64)r_7((u64)v[0]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_7((u64)v[0]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: int_sqrt %u/4449 same\n", 4449 - bad); total += bad; cases += 4449; cond_resched();
	bad = 0; for (i = 0; i < 4440; i++) { const u64 *v = kf_v8 + 7 * i; u64 w = (u64)r_8((u64)v[0]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_8((u64)v[0]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: nsecs_to_jiffies64 %u/4440 same\n", 4440 - bad); total += bad; cases += 4440; cond_resched();
	bad = 0; for (i = 0; i < 4440; i++) { const u64 *v = kf_v9 + 7 * i; u64 w = (u64)r_9((u64)v[0]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_9((u64)v[0]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: nsec_to_clock_t %u/4440 same\n", 4440 - bad); total += bad; cases += 4440; cond_resched();
	bad = 0; for (i = 0; i < 4500; i++) { const u64 *v = kf_v10 + 7 * i; u64 w = (u64)r_10((u64)v[0], (u64)v[1], (u64)v[2], (u32)v[3]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_10((u64)v[0], (u64)v[1], (u64)v[2], (u32)v[3]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: calc_load_n %u/4500 same\n", 4500 - bad); total += bad; cases += 4500; cond_resched();
	bad = 0; for (i = 0; i < 4324; i++) { const u64 *v = kf_v11 + 7 * i; u64 w = (u64)r_11((u64)v[0], (u32)v[1]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_11((u64)v[0], (u32)v[1]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: int_pow %u/4324 same\n", 4324 - bad); total += bad; cases += 4324; cond_resched();
	bad = 0; for (i = 0; i < 4371; i++) { const u64 *v = kf_v12 + 7 * i; u64 w = (u64)r_12((u64)v[0], (u64)v[1]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_12((u64)v[0], (u64)v[1]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: to_ratio %u/4371 same\n", 4371 - bad); total += bad; cases += 4371; cond_resched();
	bad = 0; for (i = 0; i < 4371; i++) { const u64 *v = kf_v13 + 7 * i; u64 w = (u64)r_13((u32)v[0]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_13((u32)v[0]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: __usecs_to_jiffies %u/4371 same\n", 4371 - bad); total += bad; cases += 4371; cond_resched();
	bad = 0; for (i = 0; i < 4438; i++) { const u64 *v = kf_v14 + 7 * i; u64 w = (u64)r_14((s64)v[0], (s64)v[1]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_14((s64)v[0], (s64)v[1]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: ktime_add_safe %u/4438 same\n", 4438 - bad); total += bad; cases += 4438; cond_resched();
	bad = 0; for (i = 0; i < 4302; i++) { const u64 *v = kf_v15 + 7 * i; u64 w = (u64)r_15((u64)v[0], (u32)v[1]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_15((u64)v[0], (u32)v[1]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: ZSTD_estimateDDictSize %u/4302 same\n", 4302 - bad); total += bad; cases += 4302; cond_resched();
	bad = 0; for (i = 0; i < 4361; i++) { const u64 *v = kf_v16 + 7 * i; u64 w = (u64)r_16((u64)v[0], (u64)v[1]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_16((u64)v[0], (u64)v[1]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: ZSTD_decodingBufferSize_min %u/4361 same\n", 4361 - bad); total += bad; cases += 4361; cond_resched();
	bad = 0; for (i = 0; i < 4398; i++) { const u64 *v = kf_v17 + 7 * i; u64 w = (u64)r_17((u8)v[0], (s32)v[1], (u32)v[2]) & 0xffffffffull; if (w != v[6] || w != ((u64)c_17((u8)v[0], (s32)v[1], (u32)v[2]) & 0xffffffffull)) bad++; }
	pr_info("FOUNDRY: inat_get_group_attribute %u/4398 same\n", 4398 - bad); total += bad; cases += 4398; cond_resched();
	bad = 0; for (i = 0; i < 4356; i++) { const u64 *v = kf_v18 + 7 * i; u64 w = (u64)r_18((u32)v[0]) & 0xffull; if (w != v[6] || w != ((u64)c_18((u32)v[0]) & 0xffull)) bad++; }
	pr_info("FOUNDRY: _bin2bcd %u/4356 same\n", 4356 - bad); total += bad; cases += 4356; cond_resched();
	bad = 0; for (i = 0; i < 256; i++) { const u64 *v = kf_v19 + 7 * i; u64 w = (u64)r_19((u8)v[0]) & 0xffffffffull; if (w != v[6] || w != ((u64)c_19((u8)v[0]) & 0xffffffffull)) bad++; }
	pr_info("FOUNDRY: _bcd2bin %u/256 same\n", 256 - bad); total += bad; cases += 256; cond_resched();
	bad = 0; for (i = 0; i < 1354; i++) { const u64 *v = kf_v20 + 7 * i; u64 w = (u64)r_20((s32)v[0], (u32)v[1], (u32)v[2]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_20((s32)v[0], (u32)v[1], (u32)v[2]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: encode_dr7 %u/1354 same\n", 1354 - bad); total += bad; cases += 1354; cond_resched();
	bad = 0; for (i = 0; i < 4366; i++) { const u64 *v = kf_v21 + 7 * i; u64 w = (u64)r_21((u32)v[0]) & 0xffffffffull; if (w != v[6] || w != ((u64)c_21((u32)v[0]) & 0xffffffffull)) bad++; }
	pr_info("FOUNDRY: x86_family %u/4366 same\n", 4366 - bad); total += bad; cases += 4366; cond_resched();
	bad = 0; for (i = 0; i < 1773; i++) { const u64 *v = kf_v22 + 7 * i; u64 w = (u64)r_22((u32)v[0]) & 0xffffffffull; if (w != v[6] || w != ((u64)c_22((u32)v[0]) & 0xffffffffull)) bad++; }
	pr_info("FOUNDRY: apic_flat_calc_apicid %u/1773 same\n", 1773 - bad); total += bad; cases += 1773; cond_resched();
	bad = 0; for (i = 0; i < 4371; i++) { const u64 *v = kf_v23 + 7 * i; u64 w = (u64)r_23((u32)v[0]) & 0xffffffffull; if (w != v[6] || w != ((u64)c_23((u32)v[0]) & 0xffffffffull)) bad++; }
	pr_info("FOUNDRY: round_pipe_size %u/4371 same\n", 4371 - bad); total += bad; cases += 4371; cond_resched();
	bad = 0; for (i = 0; i < 256; i++) { const u64 *v = kf_v24 + 7 * i; u64 w = (u64)r_24((u8)v[0]) & 0xffffffffull; if (w != v[6] || w != ((u64)c_24((u8)v[0]) & 0xffffffffull)) bad++; }
	pr_info("FOUNDRY: hex_to_bin %u/256 same\n", 256 - bad); total += bad; cases += 256; cond_resched();
	bad = 0; for (i = 0; i < 4350; i++) { const u64 *v = kf_v25 + 7 * i; u64 w = (u64)r_25((u32)v[0]) & 0xffffffffull; if (w != v[6] || w != ((u64)c_25((u32)v[0]) & 0xffffffffull)) bad++; }
	pr_info("FOUNDRY: x86_stepping %u/4350 same\n", 4350 - bad); total += bad; cases += 4350; cond_resched();
	bad = 0; for (i = 0; i < 4342; i++) { const u64 *v = kf_v26 + 7 * i; u64 w = (u64)r_26((s32)v[0]) & 0xffffffffull; if (w != v[6] || w != ((u64)c_26((s32)v[0]) & 0xffffffffull)) bad++; }
	pr_info("FOUNDRY: common_branch_type %u/4342 same\n", 4342 - bad); total += bad; cases += 4342; cond_resched();
	bad = 0; for (i = 0; i < 4339; i++) { const u64 *v = kf_v27 + 7 * i; u64 w = (u64)r_27((s32)v[0]) & 0xffffffffull; if (w != v[6] || w != ((u64)c_27((s32)v[0]) & 0xffffffffull)) bad++; }
	pr_info("FOUNDRY: num_digits %u/4339 same\n", 4339 - bad); total += bad; cases += 4339; cond_resched();
	bad = 0; for (i = 0; i < 2154; i++) { const u64 *v = kf_v28 + 7 * i; u64 w = (u64)r_28((u32)v[0], (u64)v[1]) & 0xffffffffull; if (w != v[6] || w != ((u64)c_28((u32)v[0], (u64)v[1]) & 0xffffffffull)) bad++; }
	pr_info("FOUNDRY: __kfifo_max_r %u/2154 same\n", 2154 - bad); total += bad; cases += 2154; cond_resched();
	bad = 0; for (i = 0; i < 4343; i++) { const u64 *v = kf_v29 + 7 * i; u64 w = (u64)r_29((s32)v[0]) & 0xffffffffull; if (w != v[6] || w != ((u64)c_29((s32)v[0]) & 0xffffffffull)) bad++; }
	pr_info("FOUNDRY: xfeature_size %u/4343 same\n", 4343 - bad); total += bad; cases += 4343; cond_resched();
	bad = 0; for (i = 0; i < 4380; i++) { const u64 *v = kf_v30 + 7 * i; u64 w = (u64)r_30((u8)v[0], (u8)v[1]) & 0xffffffffull; if (w != v[6] || w != ((u64)c_30((u8)v[0], (u8)v[1]) & 0xffffffffull)) bad++; }
	pr_info("FOUNDRY: inat_get_xop_attribute %u/4380 same\n", 4380 - bad); total += bad; cases += 4380; cond_resched();
	bad = 0; for (i = 0; i < 4366; i++) { const u64 *v = kf_v31 + 7 * i; u64 w = (u64)r_31((u32)v[0]) & 0xffull; if (w != v[6] || w != ((u64)c_31((u32)v[0]) & 0xffull)) bad++; }
	pr_info("FOUNDRY: fs_ftype_to_dtype %u/4366 same\n", 4366 - bad); total += bad; cases += 4366; cond_resched();
	bad = 0; for (i = 0; i < 3954; i++) { const u64 *v = kf_v32 + 7 * i; u64 w = (u64)r_32((u16)v[0]) & 0xffull; if (w != v[6] || w != ((u64)c_32((u16)v[0]) & 0xffull)) bad++; }
	pr_info("FOUNDRY: fs_umode_to_ftype %u/3954 same\n", 3954 - bad); total += bad; cases += 3954; cond_resched();
	bad = 0; for (i = 0; i < 4356; i++) { const u64 *v = kf_v33 + 7 * i; u64 w = (u64)r_33((u32)v[0]) & 0xffull; if (w != v[6] || w != ((u64)c_33((u32)v[0]) & 0xffull)) bad++; }
	pr_info("FOUNDRY: tty_get_char_size %u/4356 same\n", 4356 - bad); total += bad; cases += 4356; cond_resched();
	bad = 0; for (i = 0; i < 4451; i++) { const u64 *v = kf_v34 + 7 * i; u64 w = (u64)r_34((u64)v[0]) & 0xffffffffull; if (w != v[6] || w != ((u64)c_34((u64)v[0]) & 0xffffffffull)) bad++; }
	pr_info("FOUNDRY: perf_reg_validate %u/4451 same\n", 4451 - bad); total += bad; cases += 4451; cond_resched();
	bad = 0; for (i = 0; i < 2200; i++) { const u64 *v = kf_v35 + 7 * i; u64 w = (u64)r_35((u64)v[0], (u64)v[1], (u64)v[2], (u64)v[3]) & 0xffffffffffffffffull; if (w != v[6] || w != ((u64)c_35((u64)v[0], (u64)v[1], (u64)v[2], (u64)v[3]) & 0xffffffffffffffffull)) bad++; }
	pr_info("FOUNDRY: memblock_addrs_overlap %u/2200 same\n", 2200 - bad); total += bad; cases += 2200; cond_resched();
	bad = 0; for (i = 0; i < 4356; i++) { const u64 *v = kf_v36 + 7 * i; u64 w = (u64)r_36((s32)v[0]) & 0xffull; if (w != v[6] || w != ((u64)c_36((s32)v[0]) & 0xffull)) bad++; }
	pr_info("FOUNDRY: uart_iotype_mmio %u/4356 same\n", 4356 - bad); total += bad; cases += 4356; cond_resched();
	bad = 0; for (i = 0; i < 4360; i++) { const u64 *v = kf_v37 + 7 * i; u64 w = (u64)r_37((u32)v[0]) & 0xffull; if (w != v[6] || w != ((u64)c_37((u32)v[0]) & 0xffull)) bad++; }
	pr_info("FOUNDRY: device_link_flag_is_sync_state_only %u/4360 same\n", 4360 - bad); total += bad; cases += 4360; cond_resched();
	bad = 0; for (i = 0; i < 4443; i++) { const u64 *v = kf_v38 + 7 * i; u64 w = (u64)r_38((u64)v[0]) & 0xffull; if (w != v[6] || w != ((u64)c_38((u64)v[0]) & 0xffull)) bad++; }
	pr_info("FOUNDRY: fault_in_kernel_space %u/4443 same\n", 4443 - bad); total += bad; cases += 4443; cond_resched();
	bad = 0; for (i = 0; i < 4355; i++) { const u64 *v = kf_v39 + 7 * i; u64 w = (u64)r_39((s32)v[0]) & 0xffull; if (w != v[6] || w != ((u64)c_39((s32)v[0]) & 0xffull)) bad++; }
	pr_info("FOUNDRY: uart_iotype_io %u/4355 same\n", 4355 - bad); total += bad; cases += 4355; cond_resched();
	bad = 0; for (i = 0; i < 4438; i++) { const u64 *v = kf_v40 + 7 * i; u64 w = (u64)r_40((u64)v[0]) & 0xffffffffull; if (w != v[6] || w != ((u64)c_40((u64)v[0]) & 0xffffffffull)) bad++; }
	pr_info("FOUNDRY: FSE_isError %u/4438 same\n", 4438 - bad); total += bad; cases += 4438; cond_resched();
	bad = 0; for (i = 0; i < 4443; i++) { const u64 *v = kf_v41 + 7 * i; u64 w = (u64)r_41((u64)v[0]) & 0xffffffffull; if (w != v[6] || w != ((u64)c_41((u64)v[0]) & 0xffffffffull)) bad++; }
	pr_info("FOUNDRY: HUF_isError %u/4443 same\n", 4443 - bad); total += bad; cases += 4443; cond_resched();
	bad = 0; for (i = 0; i < 4442; i++) { const u64 *v = kf_v42 + 7 * i; u64 w = (u64)r_42((u64)v[0]) & 0xffffffffull; if (w != v[6] || w != ((u64)c_42((u64)v[0]) & 0xffffffffull)) bad++; }
	pr_info("FOUNDRY: ZSTD_isError %u/4442 same\n", 4442 - bad); total += bad; cases += 4442; cond_resched();
	bad = 0; for (i = 0; i < 4442; i++) { const u64 *v = kf_v43 + 7 * i; u64 w = (u64)r_43((u64)v[0]) & 0xffffffffull; if (w != v[6] || w != ((u64)c_43((u64)v[0]) & 0xffffffffull)) bad++; }
	pr_info("FOUNDRY: ZSTD_getErrorCode %u/4442 same\n", 4442 - bad); total += bad; cases += 4442; cond_resched();
	pr_info("FOUNDRY: functions=44 cases=%u differences=%u %s\n", cases, total, total ? "FAIL" : "PASS");
	emergency_restart();
	return 0;
}
late_initcall_sync(kf_probe);
