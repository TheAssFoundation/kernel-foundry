# Backlog · Anvil

| ID | Requested | Requirement and acceptance | Status | Remaining / evidence |
|---|---|---|---|---|
| A3-1 | 2026-12-24 | Checker patches from the phase 3 handoff, applied and tested | Verified | commits 21d7ee5..86b4f67, tests |
| A3-2 | 2026-12-24 | Weak results judged again, no model | Verified | 2,562 -> 833, `evidence/anvil-phase3/compare-after.txt` |
| A3-3 | 2026-12-24 | Verified results judged again too (owner: yes) | Verified | all carry inputs version 3 |
| A3-4 | 2026-12-24 | Fable on 15 exhausted, at most 45 calls | Verified | 28 calls, `evidence/anvil-phase3/fable-trial.json` |
| A3-5 | 2026-12-24 | The rest of the failed functions, plus those recovered (188 + 8) | Blocked | owner chooses Sonnet, Fable or later; asked 24 December, no answer |
| A3-6 | 2026-12-24 | Better inputs for weak ones: alignment, then libFuzzer | Verified | 0.3.0, 0.4.0 |
| A3-7 | 2026-12-24 | Unsupported functions (11,644): kernel state as input (T3). Accept: `preempt_schedule_thunk`, `current_task`, `contig_page_data` no longer stop a function that never depends on them | Pending | next phase in the handoff |
| A3-8 | 2026-12-24 | 833 still weak | Pending | nested objects, contention, machine-dependent instructions |
| A3-9 | 2026-12-24 | `cpuid` differs between processor cores; the checker calls it a failed translation | Pending | pin both runs to one core |
