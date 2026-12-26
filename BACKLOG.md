# Backlog · Anvil

| ID | Requested | Requirement and acceptance | Status | Remaining / evidence |
|---|---|---|---|---|
| A3-1 | 2026-12-24 | Checker patches from the phase 3 handoff, applied and tested | Verified | commits 21d7ee5..86b4f67, tests |
| A3-2 | 2026-12-24 | Weak results judged again, no model | Verified | 2,562 -> 833, `evidence/anvil-phase3/compare-after.txt` |
| A3-3 | 2026-12-24 | Verified results judged again too (owner: yes) | Verified | all carry inputs version 3 |
| A3-4 | 2026-12-24 | Fable on 15 exhausted, at most 45 calls | Verified | 28 calls, `evidence/anvil-phase3/fable-trial.json` |
| A3-5 | 2026-12-24 | The rest of the failed functions, plus those recovered (188 + 5) | Verified | owner ran all 188 with Sonnet: 172 verified, 16 weak; the 5 exhausted wait for new inputs |
| A3-6 | 2026-12-24 | Better inputs for weak ones: alignment, then libFuzzer | Verified | 0.3.0, 0.4.0 |
| A3-7 | 2026-12-24 | Unsupported functions (11,644): kernel state as input (T3). Accept: `preempt_schedule_thunk`, `current_task`, `contig_page_data` no longer stop a function that never depends on them | Implemented, run in progress | 0.5.0/0.5.1, commits a60dad2..; trials `evidence/anvil-t3/trial2..5.txt`; live run started 2026-12-25 06:34 |
| A3-8 | 2026-12-24 | 833 still weak | Pending | nested objects, contention, machine-dependent instructions |
| A3-9 | 2026-12-24 | `cpuid` differs between processor cores; the checker calls it a failed translation | Verified for functions with a world | trapped and answered from the input (`test_privileged_instructions_are_recorded`) |
| A4-1 | 2026-12-25 | "Process the rest": all set-aside functions plus T3 and T4 (20,738). Accept: every one is verified, weak, or set aside with an exact reason | In Progress | live run, Sonnet, owner said start now; 11,000 calls per run, then start again |
| A4-2 | 2026-12-25 | Stored results that kept kernel data uncompared (44 of 14,753, 24 of them verified) judged again | In Progress | requeued, `evidence/anvil-t3/audit.json` |
| A4-3 | 2026-12-25 | False "needs X, which its unit does not emit" (3,855 functions) | Verified | `resolve()`; 80 of 80 reproduced, 0 of 80 after |
| A4-4 | 2026-12-25 | A long queue of new functions starved translating and checking | Verified | `test_many_new_items_do_not_starve_the_later_stages` fails without the fix |
| A4-5 | 2026-12-25 | About 700 functions belong to host programs (`scripts/`, `tools/`), not to the kernel; some were queued earlier and count in the totals (92 verified, 8 weak on 24 December) | Pending | no new ones are queued; decide whether to take the old ones out of the count |
| A4-6 | 2026-12-25 | What 0.5.1 still sets aside: `struct page` arithmetic, fixed addresses, variadic, deeper state | Pending | list the reasons after the run |
| A4-7 | 2026-12-25 | Try Haiku in place of Sonnet, in parallel, on the same functions | Verified | 60 functions: 58 pass, but 4.8 times the output tokens; `evidence/anvil-t3/haiku.txt`. Recommendation: stay with Sonnet |
| A5-0 | 2026-12-26 | Phase 5 plan, grounded in a real trial, ready to start | Implemented, owner reviews | `HANDOFF Anvil Phase 5 Into the Kernel.md` in the to-do folder; `evidence/anvil-p5/` (44 functions in a booted kernel, 174,699 cases, 0 differences, damaged control caught) |
| A5-1 | 2026-12-26 | Phase 5: verified functions run in a booted kernel, bad ones found by the boots | Pending | steps and acceptance in the handoff; not started |
| A5-2 | 2026-12-26 | Astra's conversion plan checked against 0.5.1, corrected, split over phases 5 to 8 | Implemented, owner reviews | `Kernel-Foundry-Conversion-Plan.md`; original in `evidence/anvil-p5/` |
| A5-3 | 2026-12-26 | Checker left out fields past 3,800 bytes; one lucky boot qualified a batch | Fixed in a copy, not applied | `evidence/anvil-p5/fixes/`, apply when the live run has ended |
| A5-4 | 2026-12-26 | Strong results skip the edge-case inputs; two verified functions are wrong (`choose_sched_idle_rq`, `kstrtol_from_user`) | Pending | phase 5 step 0: extra inputs always, offset check, judge again |
| A-REP1 | 2026-12-26 | Publish the current status and test setup so others can repeat it, assembled by an AI from exact instructions that carry the owner's rules and methods. Accept: works from a clean clone of the public repository | Implemented, owner reviews | `REPRODUCE.md`, `kit/`, release `anvil-0.5.1-20261226`; every step except the full run was run in a clean clone on this machine; no other machine has tried it |
| A-REP2 | 2026-12-26 | A header function reached by two paths (`a/../b.h`) is counted and translated twice: 26,286 verified records are 25,643 functions | Pending | normalise the path in `census.py` when the live run has ended; until then report the lower number |
