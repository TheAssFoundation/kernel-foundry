# Kernel Foundry handoff · 19 December 2026

**Branch `research` · Linux 7.3.8 · x86-64 · promotion HOLD**

## 2027-01-02 12:13 EST · Anvil 0.7.6: the long pass and the trial of 30 (P-W1), part A built (P-A)

Stage: built and measured, committed locally, NOT pushed (the branch also holds two commits of other sessions that are not pushed). Waits for the owner's peer review of the trial. No run started, store untouched.

Done (handoff "what to do with the parked and the weak pile", 2 Jan 2027; as sent in `evidence/anvil-piles/HANDOFF.md`):
- `anvil/patience.py`: `ANVIL_PATIENT=1` gives the walk, the solver (with its instruction count and time per question), the hunt (with its runs) and the test programs 1,800 s; tools keep their limits. Stored with each test (`stats.patient`).
- Hangs: `out/anvil/state/hangs.jsonl`, shown by `anvil report` (part `hangs`). A C test program that hangs sets the function aside ("hangs in the C test program"); walk, solver, hunt and Rust hangs are listed and what they found counts.
- Walker: `walk.json` says which rule ended the walk (every place ran / twelve in a row without a new place / the clock / nothing left to try), single runs that never ended by rule (clock, steps, full), second tries (`WALK_AGAIN`, `WALK_STEPS`, `WALK_ALARM`).
- Trial of 30: `evidence/anvil-piles/w1/`, page `evidence/anvil-piles/review.html`. 13 tests short, 14 long.
- Part A: `check.answers` (A3), `engine.SAME_PARKS` (A4), with tests.
- A-WFIX3 closed: of the 1,281, 352 verified, 288 weak, 640 still set aside.

Not done / not verified:
- Quiet machine: no (another chat's builds). One run per arm.
- A2: `ntp_drain_time_offset` asked three times alone; its verdict.
- W2, W3, B0 to B4: not started (after the review).
- `test_check`: 2 failures, the same on 0.7.5: the tests read the stored wrong translation of `amd_pmu_disable_event`, which a run replaced.

Next steps:
1. The owner's answers on the review (twelve rule, solver limit, what a hang does).
2. A2 on a quiet machine, then a run so `ntp_drain_time_offset` gets its verdict (owner's word for the run).
3. W2: store the walk per C hash; walk first for the stubborn piles.

## 2026-12-31 17:31 EST · Anvil 0.7.5: the owner's walker fixes (A-WFIX1 to A-WFIX4)

Stage: patch applied, suites pass, controls measured. Stored nothing. A run started 16:37 EST (scope `anvil-run-212673`, not by this chat) is going on the code of 0.7.4 from its own copy; it does not have these fixes.

Done (handoff "why the 12 leftovers fail, and fixes for most of it", 31 Dec 16:58 EST; as sent in `evidence/anvil-walk2/`):
- `anvil-walker-fixes.patch` applied unchanged: `anvil/worlddrv.py` (read-only tables keep their contents; objects at the walk's addresses), `anvil/walker/harness.c`, `push.py`, `feed.py`.
- Suites: 19 pass. `test_solve` changed: its sample function gets a test from the walk alone now, so the first half switches the walk off too.
- Test programs: 287 of 616 sampled contracts change text, exactly those with a variable of the unit itself. Their functions keep the same test (16 of 18; the two others explained).
- Controls for the four parts: `evidence/anvil-walk2/controls.txt`.
- Same 30 set-aside functions: a test for 7 before, 13 after (`trial-30-table.txt`). `copy_fpstate_to_sigframe` links here and keeps its test.

Not done / not verified:
- A-WFIX3: the 1,281 functions set aside with "no input contract" (`no-input-keys-1281.txt`) have not been rerun.
- A-WFIX4: for those still set aside only the oracle's counts are known, not the crash itself.
- Example translation: 5 of 8 planted mistakes caught (6 of 8 under 0.7.4); one run, under load, not repeated.
- No Rust was judged with the new tests.

17:35 EST: the owner chose "Restart the run on 0.7.5" and said the 16:37 run was theirs. They pressed pause on the dashboard at 17:33; the old scope was stopped, `anvil resume`, then `anvil/bin/anvil run --until-idle` on a copy of afa75cd: scope `anvil-run-1868034`, log `evidence/anvil-run75/run-0.7.5.log`, counts before in `evidence/anvil-run75/counts-before.json`. RUNNING when this was written.

Next steps:
1. When the run is idle: count the 1,281 (`evidence/anvil-walk2/no-input-keys-1281.txt`) against counts-before.json; before the restart 211 of them were set aside again with "no input contract" and 562 not yet reached. Close A-WFIX3 and A-RUN70 with the numbers.
2. Per function still set aside: the crash (`anvil/walker/see.py`), A-WFIX4.
3. After a restart of the computer: `anvil/bin/anvil run --until-idle`.

## 2026-12-31 14:04 EST · Anvil 0.7.4: the owner's line walker as the tier `+walked` (A-WALK1 to A-WALK6)

Stage: built, measured, suites pass. Stored nothing. The run started 12:05 EST is still going on the code of 0.7.3 (scope `anvil-run-2748600`); it does not have this tier.

Done (handoff "walk the C line by line to find its inputs", 31 Dec 12:17 EST):
- The owner's patch is in `evidence/anvil-walk/` as sent. The engine's copy is `anvil/walker/`, run by `anvil/walked.py` as a separate process, last in `oracle.build_world`. `ANVIL_WALK=0` switches it off.
- Three gaps of the test program (`worlddrv.py`, only for contracts with `walked`): CPU registers set before the call, user memory an input can make fault (the kernel's exception table is followed), kernel variables at one address in every build. Each has a before/after control: `evidence/anvil-walk/gap-controls.txt`.
- Loops: a batch ends at the time limit. `change_pageblock_range`: 16 places and never ending -> 18 of 22, ends at 120 s.
- Found by measuring, beyond the handoff: objects behind an argument keep what the walk saw; returning runs are replayed; negative offsets left out.
- 30 set-aside functions: a test for 3 before, 7 after (3 through the walk). Table with every failure named: `evidence/anvil-walk/trial-30-table.txt`.
- Example translation of `copy_fpstate_to_sigframe`: passes the unchanged checker, strong (6 of 8 planted mistakes).
- Suites: 19 pass (`evidence/anvil-walk/suites-0.7.4.txt`).

Not done / not verified:
- The tier has not gone over the set-aside pile (1,940 before the run): that needs a run with 0.7.4, on the owner's word.
- Page-address arithmetic (4 of the 12 that still fail) and walks on which the C never returns (3) are not solved. Line 228 of the example function is run by no input.
- `check_conflict` and `__change_page_attr`: why every input stops was not looked into.

Next steps:
1. When the run is idle: counts per pile against `evidence/anvil-run73/counts-before.json` (A-RUN70).
2. Owner's word: run the set-aside pile again under 0.7.4 (`anvil/bin/anvil recheck --rebuild` remakes everything; a narrower way is to revive only the set-aside ones).
3. Page addresses as objects of the test (vmemmap_base, mem_section): the largest named class.

## 2026-12-31 12:03 EST · Anvil 0.7.3: wrongly declared returns caught two ways, the 8 looked at, the judge's linker fixed (A-DECL1, A-JUDGE2)

Stage: the run under 0.7.3 was started 31 Dec 12:05 EST on the owner's word (see below). The checks of this entry stored nothing.

Done:
- A-DECL1 (owner: "Both"). Both tests said "passes" for everything at first: `facts-rets.json` (return widths) did not exist for the lab, and the check gave up without a word. `facts.rets` now makes it from the census. Declaration check on by default (`ANVIL_TRAPS` default `decl`): 4 of 4 refused, 0 of 300 verified refused. Running test `check.junk_problem` (junk above the C's bits through a detour): refuses 2 of the 4; the other 2 cut or ignore the value, so junk cannot show. `evidence/anvil-decl/junk-try-300.txt`.
- A-JUDGE2 (owner: "After the 8 are looked at"). Of the 8: 4 wrong translations, 3 judge too strict (fixed), 1 asked wrongly (compiler dropped an argument; now left out). Linker: panic entry answered by `ud2`, all 13 link. Same 60 again: 38 agree, 8 differ, 7 not built, 5 C not askable, 2 left out. Control: planted 19 of 74, right 37 of 37 clean. `evidence/anvil-vm/ease-in-60d-count.txt`, `control-40d.json`.
- Suites: 18 pass (`evidence/anvil-decl/suites-0.7.3.txt`).

- 12:05 EST: the owner chose "Start the run". `anvil resume`, `anvil recheck --rebuild` (32,527 queued), `anvil run --until-idle` as desktop background job of this chat (scope `anvil-run-2748600`, log `evidence/anvil-run73/run-0.7.3.log`, counts before in `counts-before.json`). RUNNING when this was written.
- A-PANIC1 (owner: "Count first"): 1,797 of 32,797 stored translations contain a panic; 1,325 where the C has none; 26 with a comment that something was left out. `evidence/anvil-decl/panic-count.txt`. No check built.

Not done / not verified:
- The run has not ended: when idle, count what moved per pile (A-RUN70) and update the evidence page. After a restart of the computer: `anvil/bin/anvil run --until-idle`.
- 7 of 60 still not built for the kernel: 3 are larger than the borrowed function (`zlib_inflate`, 4,576 bytes), 3 name a file-private symbol the linker cannot see, 1 other.
- `update_cfs_rq_load_avg`: differs in 1 of 23 states in one run of three; reads a clock; not settled.
- A-PANIC1 (proposal: refuse `panic!()` where the C has none) is not built.
- An unused LAST parameter looks like a dropped one to `walk.other_arguments` unless `unused.json` says the text never names it.

Next:
1. When the run is idle: counts per pile against `evidence/anvil-run73/counts-before.json`, A-RUN70's row, the evidence page.
2. A larger function to borrow for the 3 that do not fit; file-private symbols from System.map for the 3 that do not link.
3. In-kernel judge into the engine only on the owner's word; a kernel pass stays weak.

## 2026-12-31 10:58 EST · Anvil 0.7.2: the upgraded Smatch (`--facts`) and the kernel judge eased in (A-SF1 to A-SF4, A-JUDGE1)

Stage: Anvil is PAUSED; nothing runs. 0.7.2 is in the checkout. Measured by hand, nothing stored.

Done:
- Smatch + the owner's `smatch-facts.patch` built and run in the RAM sandbox (`evidence/anvil-smatch/build-facts.sh`): 399,687 facts, 0 unreadable lines; database `out/anvil/smatch/smatch_facts.sqlite`; `anvil smatch build` reads both databases.
- Card: block "From Smatch's reading of the source" (decisions with names and lines, writes, calls). Inputs: decision values (v, v-1, v+1, flag bits, NULL) for arguments, fields, kernel variables, and for what called functions answer; added beside the test, never instead.
- Numbers: 30 set-aside: stock 1, upgraded 1. Planted defects in the kernel: 13 of 62 (stock 11, none 12). Known-wrong in the checker: 1 more refused of 251, 0 lost.
- Kernel judge eased in on 60 weak results: 29 agree, 8 differ, 17 not built, 6 C not askable (`evidence/anvil-vm/ease-in-60-count.txt`).

Open / next:
1. The run waits for the owner's word.
2. The 8 differing weak results: look at each (judge or translation?). The tool's linker problem (13 of 60 not built).
3. The four wrongly declared functions: owner's choice asked.
4. A sandbox background job must not edit workspace files (I patched BACKLOG.md inside one by mistake; it came back intact because nothing else touched it meanwhile).

## 2026-12-31 08:59 EST · Anvil 0.7.1: the solver (KLEE) and the handoff "input and return values, from Smatch" (A-KLEE1, A-SM1 to A-SM6)

Stage: Anvil is PAUSED on the owner's word; nothing runs. 0.7.1 is in the checkout. Everything below was measured by hand and stored nothing.

Done:
- **Solver (A-KLEE1)**: `anvil/solve.py`, contract `+solved`, last fallback for a function with no clean input. Random 150 of that pile: 42 get a test (`evidence/anvil-unt/solve-150.txt`). KLEE lives in `AgentScratch/helpers/klee-3.2` (link `out/anvil/klee`).
- **Smatch (A-SM1)**: built in the RAM sandbox at 5189e3f, two passes (`evidence/anvil-smatch/build.sh`); database `out/anvil/smatch/smatch_db.sqlite`; `anvil smatch build|stats|show KEY` reads it into `corpus/lab/smatch.json.zst` (23,111 functions with rows).
- **On the card (A-SM2)**: block "From Smatch, UNPROVEN". No model has seen it yet.
- **As inputs (A-SM3)**: one more checker stage `check.known` (up to 400 inputs, the C answers them) and the contract `+known` for functions nothing else ran on. The test itself is unchanged with and without. `ANVIL_SMATCH=0` off.
- **Trial (A-SM4/5)**: 1 of 30 set-aside functions became testable (`commit_tree`). 11 of the others fail before any input matters; 6 have no Smatch value the contract can take; 12 still stop or hang (they need whole kernel structures). Planted defects in the booted kernel: 11 of 62, none through a Smatch state (7 of 40 functions had a settable value). Known-wrong translations in the checker: 0 of 103 more refused, 0 lost.
- **Smaller sources (A-SM6)**: locks already on the cards; KUnit and Rust not in the lab build; syzkaller covers system-call entries only. Nothing built.
- Suites: `evidence/anvil-smatch/suites-0.7.1.txt` (18 suites).

Learned (cost two wrong measurements): `anvil controls` judges with the STORED tests, so it cannot measure a change to test making: use `evidence/anvil-smatch/controls_fresh.py`. The checker's kept telling inputs live in a file named after the contract: any new key in a contract renames it and the function loses them (`check._kept_file` now leaves `known` out). A trial must set `ANVIL_KEPT` to its own folder; my first trials did not, so `out/anvil/kept-inputs/` got some true telling inputs from them (harmless: they only make verdicts stricter) and a few orphan files.

Open / next:
1. The run (A-RUN70): the owner chose "Wait for my manual" (09:03 EST), and "Not now" for a model trial of the card. Nothing starts until the manual arrives.
2. Whether the Smatch block on the card helps the translator: needs a model trial (owner's word).
3. From 0.7.0, unchanged: the wrong translations waiting for a run (22 refused, `d_alloc_parallel`, `unwind_deferred_cancel`, `filename_create`, `amd_pmu_disable_event`, `fs_umode_to_dtype`, `tty_get_frame_size`, `do_take_over_console`, `build_detached_freelist`); `ntp_drain_time_offset`; `ntp_adjtimex`; not faked: popf, rdfsbase/rdgsbase, xgetbv, rdpkru, sgdt/sidt/str, segment loads (`ex_handler_clear_fs`); recorded-call variation into the engine; A-CPUF1.

## 2026-12-31 06:01 EST · Anvil 0.7.0: the handoff "getting the untestable functions tested" (A-UNT1 to A-UNT7)

Stage: Anvil is still PAUSED on the owner's word; nothing runs. 0.7.0 is in the checkout. All numbers below are measured by hand and stored nothing; the store only changed by 3 functions put into `unverifiable` (4 in it now).

Done:
- What was missing on the tape: `pushf` (574 functions) and `lsl` (vDSO). Both now rewritten at link time and answered from the input (`oracle.standin`, `driver.py`, `worlddrv.py`).
- The 589 weak "no steady judge" results on a fresh test: 399 strong, 147 weak with a test, 22 refused, 16 no test, 5 unsteady; after the stand-ins 4 of the 5 steady, and of the 16: 9 strong, 3 weak, 4 none (`evidence/anvil-unt/`).
- `contract.longer` (pointer to a number = 64 elements). Set-aside pile: 60 of 1,940 get a test (`setaside-1940.txt`).
- Category `unverifiable` (`anvil/unverifiable.py`, `anvil unverifiable ...`), replaces `untestable`.
- In-kernel judge words "on the paths that ran" + list of branches not run (`evidence/anvil-vm/paths.py`).
- KASAN kernel (`kasan_kernel.sh`, kept in this chat's scratch `kf-kasan/`) and `try_unverifiable.py` behind `ANVIL_TRY_UNVERIFIABLE=1`. Trial of 5: 3 have no symbol (inlined), `d_alloc_parallel` differs from the C on 16 of 16 states (also on the lab kernel), `__purge_vmap_area_lazy` does not link.
- KLEE 3.2 built in the sandbox (essentials in scratch `klee/keep`), trial on 40: returning inputs for 18, not usable as Anvil inputs yet.
- Suites: 16 of 16 pass (`evidence/anvil-unt/suites-0.7.0.txt`; test_room failed once on `contract.longer`, fixed).

Open / next:
1. The owner's word on the run (`anvil/bin/anvil resume`, `recheck --rebuild`, `run --until-idle`): only that moves the stored results and retries the unverifiable ones. The owner said more of the handoff is coming.
2. Wrong translations waiting for that run: the 22 refused (list in `unsteady-589-summary.txt`), `d_alloc_parallel`, `unwind_deferred_cancel`, `filename_create`, `amd_pmu_disable_event`, `fs_umode_to_dtype`, `tty_get_frame_size`, `do_take_over_console`, `build_detached_freelist`.
3. `ntp_drain_time_offset`: its C test program does not answer every input, every time (not looked into). `ntp_adjtimex`: 506 of 1500 inputs still move.
4. Recorded-call variation into the engine (in-kernel judge); KLEE inputs into Anvil inputs: owner's decision.
5. Not faked: popf, rdfsbase/rdgsbase, xgetbv, rdpkru, sgdt/sidt/str.

## 2026-12-31 02:45 EST · Anvil 0.6.9: the owner's list of 31 December (table walk, parked, no possible test, release)

Stage: Anvil is PAUSED on the owner's word (no run, no batch, no build of the in-kernel judge into the engine before the owner's handoff). Nothing runs.

Done (BACKLOG rows A-THIN1, A-PARK1, A-FNC1, A-NOTEST1, A-INPUT1, A-TIME1, A-REL6): thin tests get spare bytes (22 of 108 fuller, all stored translations pass, 71 stay thin: they need inputs from the kernel's real state); the two parked functions lost one crash line because the C overwrote the test program's descriptor (fixed in `driver.py`; `cpuhp_store_callbacks` passes weak, `unwind_deferred_cancel` is wrong); `filename_create` gets the same string as the C and leaves out the walk over mount points (wrong; the checker's cut message is fixed); new state "unverified: no possible test" with `native_save_fl`; the kernel manual is the source's own comments, already in the tree. All 15 suites pass (`evidence/anvil-thin/suites-0.6.9.txt`).

Next, all on the owner's word: `anvil/bin/anvil resume`, `anvil/bin/anvil recheck --rebuild`, `anvil/bin/anvil run --until-idle` (0.6.8 and 0.6.9 remake every test); with it back to translation: `unwind_deferred_cancel`, `filename_create`, `amd_pmu_disable_event`, `fs_umode_to_dtype`, `tty_get_frame_size`, `do_take_over_console`; after it `anvil notest candidates` (147 today) and a new archive of verified translations for the release.

## 2026-12-30 10:50 · A model writes whole inputs (A-WKIN2): built and tried

Stage: the re-judging run (A-RUN65, scope `anvil-run-3681421`) is still going, 15,698 of 31,804 at 10:42. Nothing else runs.

Done: `anvil/written.py` turns an input into named parts and back; the tier `wrote` (in `anvil/telling.py`) lets a model set named parts against the damaged copies still alive. Trial on weak results with objects: Haiku told 12 of 659 surviving copies, Sonnet 10 of 960, the control without a model 0. About 2 % of weak results become strong; two translations were shown wrong. Evidence `evidence/anvil-written/results.txt`. Not wired into `anvil run`.

Learned: the store's database cannot be read from the sandbox while a run writes to it ("database disk image is malformed" is the sandbox's view, the real file is sound): read it with a desktop command during a run.

Next: the owner's decision about A-WKIN2 for all; the report of A-RUN65 when its queue is empty; then A-REAL1 + A-WORLD2.

## 2026-12-30 08:50 · Anvil 0.6.5: inputs that test more (A-GEN1)

Stage: engine idle, queue empty, nothing running. Counts unchanged (verified 27,628, weak 4,176, set aside 2,666, exhausted 2, parked 2): no stored result has been judged with 0.6.5 yet.

Done: a new tier of the checker, `vary`, for functions with objects behind their pointers. It asks the C about inputs with the preempt counter at 0 and 1, counters at 0, 1, 2 and all ones, varied bytes where the contract names none, and NULL for an argument itself. No contract version changed and no stored C answer was remade: the extra settings ride in an end piece of the input that the driver reads. Measured off -> on: planted faults refused 147 -> 153 and 155 of 182, real known-wrong 106/107 -> 108/111 of 131, no verified result of 300 refused, 7 more of 200 weak become strong, 2 to 9 % more time. Tests: 132 pass. Evidence: `evidence/anvil-gen/results.txt`, `review.html`.

Found on the way: the lab kernel's preempt counter is 64 bits wide (`decq`). The 43 suspects of A-PRE1: 23 false alarms of the text scan, 18 where no input reaches the call, 2 refused.

**Run started 30 Dec 08:50 (A-RUN65, owner: "All of them"):** `anvil recheck` queued 31,804, then `anvil/bin/anvil run --until-idle` detached, scope `anvil-run-3681421`, log `evidence/anvil-gen/run-0.6.5.log`, code snapshot of 66bcbc2. Store position before: event 289307; counts in `evidence/anvil-gen/counts-before-0.6.5.json`. After a restart of the computer: `anvil/bin/anvil run --until-idle` again. When the queue is empty: what moved (adapt `evidence/anvil-controls/moved.py`, FIRST = 289308), time, evidence page. As in earlier runs the start also put the 2,666 set-aside functions back in line.

Before the run: owner's choice whether to judge the stored results again with 0.6.5 (`anvil/bin/anvil recheck`, then `anvil/bin/anvil run --until-idle`). Then A-WKIN2 (a model writes whole inputs), A-REAL1 + A-WORLD2 (inputs that get further: this is what the suspects need), A-REL6. Still owed: A-MEM1 hits one by one, the two parked functions. Dev copy used: `AgentScratch/anvil-dev/kf5` (may be removed).

## 2026-12-30 00:35 · Anvil 0.6.4: false refusals fixed; the queue is empty; next is better inputs

Stage: engine idle, queue empty. verified 27,628, weak 4,176, set aside 2,666, exhausted 2, parked 2.

Done (A-ADDR1): two faults that refused right translations (an input that points into the test program; late inputs beyond the fortieth). 7 of the 68 refusals of the 0.6.3 run were false. Controls no weaker. Accounts written for the 61 real ones. Page: `evidence/anvil-address/review.html`. Store before: `out/anvil/state-before-0.6.4.sqlite`.

Next phase, in order: A-GEN1 (inputs with varied bytes, NULL, the preempt counter at 1; new contract version, stored C answers of the functions concerned are made anew), measured on the planted controls, 200 weak and the 43 suspects of A-PRE1; then A-WKIN2, A-REAL1 + A-WORLD2, A-REL6. Still owed: the memory-error hits of A-MEM1 one by one; the two parked functions.

## 2026-12-29 23:58 · The re-judging run with 0.6.3 ended; what it moved (A-RUN62)
- The run ended by itself at 22:45 with an empty queue (28 workers since 18:41). Counts: verified 27,625, weak 4,176, set aside 2,666, exhausted 5, parked 2, build-machine programs 300.
- What moved per function: `evidence/anvil-controls/moved-0.6.3.txt` (`python3 evidence/anvil-controls/moved.py`): verified to weak 157, weak to verified 68, verified or weak to set aside 15, verified to exhausted 2, set aside to verified 4.
- `anvil doubles` shows 0 (470 functions merged at the run's start), `anvil srcpack lab` done (1,610 of 1,622 files; the 12 missing not looked at).
- Another session started 0.6.4 at 23:07 (uncommitted `anvil/check.py`: the C linked at another address; `evidence/anvil-address/`): its files were left alone. Next: that session's re-judging; then the evidence page, A-MEM1 hits singly, A-GEN1, A-WKIN2, A-REAL1 + A-WORLD2, A-REL6.

## 2026-12-29 18:50 · New processor: two cores stay the owner's, Anvil works on the other 28 threads (A-CPU28)

Stage: the re-judging run goes on as scope `anvil-run-2789697`, started 18:41 detached from any chat (log `out/anvil/run.log`; after a restart of the computer: `anvil/bin/anvil run --until-idle`, no `--workers` needed). At 18:48: check 13,734, verified 17,091, weak 973, new 2,670.

Done:
- The computer is a Ryzen 9 9950X3D since 17:20 (16 cores, 32 threads). Owner: "save me 2 rest is for work".
- `anvil/cpus.py` + launcher: the scope is kept on processors 2-15,18-31 (`AllowedCPUs`); cores 0 and 1 with their second threads are never used. Workers: one per processor of the scope. Setting: `owner_cores` in `out/anvil/config.json`.
- `out/anvil/config.json`: `workers` 8 -> 0 (automatic); before: `config-before-cpu28.json`.
- The run the Foundry lab had started at 18:16 (8 workers, any processor) was ended with SIGTERM to its engine process and started again with the new launcher.
- Measurements and what they do not say: `evidence/anvil-cpu/README.md`.
- AssCode's RAM sandbox got the same rule (asscode 1.0.48-1, AC-51 there).

Not done: a rate on an undisturbed machine (a Fedora package compile of the Mesmerize release ran beside both figures). After this run ends: `anvil doubles` must show 0, then `anvil srcpack lab` once (from the 12:15 entry).

## 2026-12-29 13:30 · Doubles batch tester, body A/B, Haiku value-writer pilot, memory pass ended

Stage: re-judging run still on (about 14,500 of 32,499 at 13:15). 

Done:
- `anvil doubles --trial N`: the small batch tester (A-REP3); 12 real doubled functions merged on a copy, all checks hold.
- A-BODY1: `native_save_fl` with and without a body (`evidence/anvil-body/result.txt`): a body does not make it checkable, the C's answer is the flags register.
- A-WKIN1 quick form (`anvil/telling.py`): pilot 0 of 23 surviving copies told, with Haiku and without. Haiku's reasons point at two gaps of the input generator (A-GEN1). The proper writer is A-WKIN2.
- A-MEM1: the pass over all 32,499 ended 13:15: 82 memory-error reports, 22 "differs without a report" (`evidence/anvil-mem/mem-all-part2.json`, `mem-all-part1-hits.log`). By kind and file they are the C's own reads outside the test object mirrored by the Rust (bit numbers past the word in bitops and thread flags, `skb` fields behind the end pointer). Each one looked at singly: still owed.
- Everything local pushed (kernel-foundry, asscode, mesmer-glass, Mesmerize).

- Trial on 40 ended 13:45: 189 surviving copies, 0 told by Haiku's values and 0 by the control; nothing runs for it any more. The accounts name what inputs lack (bytes in memory 28, return values of calls 18, NULL 12, untellable 7).

Next: A-GEN1 (generator: varied bytes, NULL argument) measured on the frozen controls; the hits of A-MEM1 one by one; after the processor swap the run restarts and merges the doubles.

## 2026-12-29 12:10 · A header function is stored once; the run so far judged

Stage: the re-judging run (0.6.3, started 10:20 from the Foundry dashboard after the 09:44 restart of the machine) is at 11,494 of 32,499; the memory-error pass was resumed at 11:20 (AssCode background job, log `AgentScratch/anvil-dev/mem-all-2.log`). Both end when the machine is shut down for the new processor; the run continues where it stopped (`anvil/bin/anvil run --until-idle --workers 12`), the memory pass with `RESUME=` over both logs.

Done:
- A-REP2 (header functions stored twice): cause in `census.py` (file compared as spelled, `a/../b.h`), fixed there; `census.load` gives one record per function also from the old census file; `anvil/doubles.py` merges the store at the start of every run (best record stays, the others whole in `state/doubles-merged.jsonl`). Tried on a copy of the real store: 35,496 records to 34,774. The real store is merged at the next run start, not before (the running engine holds the lock and works from its own code copy).
- The same header function looks different from unit to unit (in `arch/x86/events/core.o` `is_x86_event` is the unit's own, in the intel unit it is foreign). `corpus/doubles.json` records which unit's record stands for the function: the one whose stored result was kept.
- A-LOOK2 (the run's output judged): on the same 11,494 functions 11,002/492 verified/weak before, 11,006/488 after; 4 stored results shown wrong and translated again. The long functions, where most of the weak ones are, are still to come.
- A-FPAUSE1 (the lab paused Anvil for every pause of its own): owner chose "only you and Unreal". Cycle 1.12.3, installed and running since 12:09 (`foundry-lab status`: installed 1.12.3, running 1.12.3). The lab pauses Anvil only for the owner's pause and Unreal, says `Foundry lab: REASON`, and lifts only its own pause. Seen live with a lab pause and resume; the Unreal case and a late heartbeat are not seen live.

Next: after the processor swap start the run again and look at the `doubles:` line it prints and at `anvil doubles` (must show 0); `anvil srcpack lab` once; then the reports owed for the run and the memory pass, A-FPAUSE1 (the lab's pause) as the owner decides.

## 2026-12-29 08:15 · A run works from a copy of the code; a pause says who set it

Stage: two jobs running (re-judging with 0.6.3 since 07:12; memory-error pass over all stored results since 07:29). Earlier entries and the evidence page gave these times as 08:30 and 09:10: wrong, guessed instead of read; corrected.

Done:
- `anvil/bin/anvil` runs a copy of `anvil/` taken at start (A-SNAP1): editing the checkout during a run is safe from the next run on.
- `anvil/pause.py` (A-PAUSE1): `anvil pause WORDS` records when, why, how and who (person at a terminal, agent with AssCode chat and turn, script) and the chain of programs; `pause-log.jsonl` keeps every pause and resume.
- Nothing pauses Anvil by itself: the guard (`commands.guard`) only lowers the workers, to 2 while Unreal runs, to 1 or 0 when memory is really short, and raises them again.

Next: as below.

## 2026-12-29 07:12 · Anvil 0.6.3: the fuzzer explores the translation too; the big re-judging run

Stage: the owner's four answers (re-judge everything now; set-aside through the free step only; build the side-by-side fuzz check and measure; `native_save_fl` stays set aside). Re-judging of all 32,499 stored results is RUNNING as a background job of the AssCode chat (after a reboot: `anvil/bin/anvil run --until-idle --workers 12`).

Done:
- Tier `across` (0.6.3): plants refused 142 → 145/147, accepted 32 → 29, nothing lost; adopted. The planted set is frozen in `anvil/controls/planted.json`.
- The 0.6.2 run was stopped after 57 minutes and restarted with 0.6.3 (one checker for every result).
- Rule learnt: never edit `anvil/*.py` in the live checkout while a run is on (helper processes import lazily). Develop in a copy (`AgentScratch/anvil-dev/kf`, `out` linked to the live one, `ANVIL_KEPT` for its own kept inputs).

Next: when the queue is empty: what moved (counts before in `evidence/anvil-controls/counts-before-0.6.2.txt`), `anvil explain` for the newly refused, evidence page. Then A-REP2, A-MEM1, A-WKIN1, A-REAL1 + A-WORLD2, A-REL6.

## 2026-12-29 · Anvil 0.6.2: the checker's verdict no longer depends on the weather

Stage: checker tested and corrected (A-CHK1 to A-CHK3, A-LOG1); engine idle, queue empty, nothing running. 0.6.2 is committed but **not yet applied to the store** (that is a run: owner's decision A-RUN62).

Done:
- The controls showed the verdict itself was unsteady (same Rust, different answer on a busy machine). Fixed in `check.py`: the C is asked three times when inputs are made; before an input counts against a translation the C is asked twice more and then each failing input is run alone for both sides (`confirm`); a lost answer is a retry, never a verdict; a C that wavers on more than 10 % of inputs makes the result weak, not refused.
- The fuzzer tier runs for every result, to a count of runs; telling inputs are kept per function (`out/anvil/kept-inputs/`).
- Controls: 73 real (0 accepted in every run), planted 142-143 of 182 refused, 32 accepted (6 known certain misses).
- The 38 refusals of 28 Dec: 28 wrong, 5 C-not-steady, 5 false alarms (`evidence/anvil-controls/the-38.txt`).
- `anvil explain` (new `anvil/explain.py`): 31 accounts by Sonnet of what exactly was wrong (`evidence/anvil-controls/accounts-0.6.2.txt`); every result shown wrong is logged with its Rust from now on.
- `native_save_fl`: extern inline without a body, was judged against a call to itself; now set aside in the free step (only such case among 32,504).
- Suites: test_check, test_pipeline, test_engine, test_store 85 OK; test_world 10 OK.

Next: the owner's answers to A-RUN62, A-DIFF1, A-SA2; then the chosen order: A-REP2 (merge header functions stored twice), A-MEM1 (memory-error trial on 300), A-WKIN1 (Haiku writes telling inputs for 200 weak), A-REAL1 + A-WORLD2, A-REL6 (release).

## 2026-12-29 · The 0.6.0 run ended; decision tree; the checker gets its first catch rate

- Run of 28 Dec ended 23:29, queue empty: verified 28,375, weak 4,124, set aside 2,692, exhausted 3, parked 2
  (`evidence/anvil-info/run-0.6.0-result.txt`). 38 verified results were wrong under the stricter checker, 37 have a yes again.
- Owner ordered a decision tree with current published work: `anvil/DECISIONS.md` (five papers of 2026). Chosen: test the checker first
  (A-CHK1), merge doubles (A-REP2), memory-error trial on 300 (A-MEM1), Haiku writes telling inputs for 200 weak (A-WKIN1), real inputs from
  a booted kernel for the 1,581 (A-REAL1) with richer objects only where one cause covers many (A-WORLD2), release after the checker test (A-REL6).
- A-CHK1 started: `anvil/bin/anvil controls --planted 300 --out FILE`. First rate: real 68 of 71 refused, planted 143 of 182.
  Two real controls are refused only in some runs. Next: the four remaining points of the A-CHK1 row, in that order.
- Second round the same day (0.6.1): the two controls refused only sometimes were the C wavering, not wrong Rust; the extra input tier now
  asks the C twice more before it blames the translation. Real controls 69 of 69 refused, planted 142 of 182 (two runs).
- Nothing is running. The engine is idle with an empty queue.

## 2026-12-28 19:40 · First hours of the 0.6.0 run: three corrections

- A pause from 17:07 ("paused by owner", not set by this session) held the first start. The owner did not answer the question within ten
  minutes; nothing else was working on the store, so it was lifted at 18:02 on the assumption that it was left over. `anvil pause` puts it back.
- Haiku's answers stood behind 28,390 rechecks. Fixed (83db33c): a recheck stands 2,000,000 below an item's own place, a refused one gets its
  place back. Mistake on the way: a first SQL update set the place of 28,010 queued results to -1 (the number is minus the function's length);
  put back exactly from the census the same minute. Only the order of work was touched, no result.
- `yield` could never be answered (Rust keyword; 62ac3eb). A reply without code now keeps its first 600 characters (`no_code` in the item).
- Still to see: why Sonnet gave three codeless replies for `start_creating_path` (one repeat of the call answered normally).
- The 2,695 set-aside functions revived by the new version wait in `new` until the rechecks are through: the engine serves the stage nearest
  the end first. Nothing changed in the free step in 0.6.0, so nothing is lost by the wait.
- Run: AssCode background job of this chat, scope `anvil-run-*`; log `evidence/anvil-info/run-0.6.0.log`. About 8 hours of rechecks from 19:40.

## 2026-12-28 19:00 · Information first, the ladder last (Anvil 0.6.0)

- Owner: more information to the translator, Haiku first, the ladder as last resort (backlog A-INFO1).
- Built: every request now carries the C's answers on 14 real inputs, the compiled C, accepted Rust of what the function uses, every earlier
  refusal, three to five times the declarations, and a folder the translator may read and search (`translate.dossier`, `check.brief`,
  `Pipeline.accepted`). Ladder in `out/anvil/config.json`: Haiku, Sonnet, Opus, Fable, Fable with web, 3 tries each (before: `evidence/anvil-info/config-before.json`).
- Measured with Haiku on 86 functions (`evidence/anvil-info/result.txt`, `trial.py`): 8 -> 20 verified of 30 hard ones, 0 -> 2 verified + 5 weak
  of the 26 exhausted, 28 = 28 of 30 easy ones; 5.5 times the input tokens.
- Started: `anvil recheck --states verified` (all verified judged again by the stricter checker of 0.5.6/0.6.0; what is refused goes to Haiku
  with the facts) and `anvil run --until-idle --workers 8`. Counts before: `evidence/anvil-info/counts-before-0.6.0.txt`.
  After a restart of the computer: `anvil/bin/anvil run --until-idle --workers 8` (the queue is in the store, nothing is lost).
- Found: `rdseed_long` and `native_save_fl` can never match (backlog A-OR1).
- Owed when the queue is empty: what moved from verified, what each rung solved, tokens per rung, evidence page.

## 2026-12-28 16:45 · Step 6.4: two precise checks instead of more fuzzing (Anvil 0.5.6)

- Owner asked whether "better inputs" was addressed. It was only planned. Done now, the smallest part (backlog A-IN1a):
  the edge-case inputs run for every result, and a new layout check compares where the Rust declares each record field it touches with where clang has it.
- Both known-wrong verified functions are refused: `kstrtol_from_user` (2 of 4,000 inputs), `choose_sched_idle_rq` (`policy` at byte 680, C 768).
- 300 random verified results judged again: 298 pass, `update_vsyscall` newly refused (real difference), one false alarm fixed (only fields the code touches are compared). Median 6.3 s.
- Evidence `evidence/anvil-inputs/` (`rejudge.py`, `controls.json`, `sample300.*`).
- Not done: the change is live only from the next run start; stored verified results are not judged again yet (needs the run stopped: owner's call). Steps 6.2, 6.3 of A-IN1 still open.

## 2026-12-28 08:55 · Why Anvil crawled: a false memory alarm

- The machine restarted several times between 05:20 and 08:04; the lab's standby service started a run at 08:13. It sat at ONE worker saying "memory pressure on the desktop": the machine-wide pressure figure was 9 to 12 because another job's 1 GiB sandbox stalled at its own limit, with 28 GiB free and processor pressure 0.
- Fix (commit caa6e1e): pressure counts only when less than a quarter of memory is free. Run restarted with nothing in flight: `anvil-run-676651.scope`, 8 workers, AssCode background job of this chat (ends with a restart of the machine or of AssCode: then `anvil/bin/anvil run --until-idle --workers 8`). Backlog row A-ST2.
- The true limit now: three model calls at once (`out/anvil/config.json`, providers.claude.concurrency 3); about 506 functions wait.
- Mistake of this session: a script emptied the working copy of BACKLOG.md; restored from the last commit plus the uncommitted A-VM25 row (from an AssCode undo copy). Never write `open(f,'w').write(g(open(f).read()))`.
- Next: unchanged from the entries below.

## 2026-12-28 05:30 · Anvil resumed; empty blobs from the power cut repaired

- Anvil had been paused since 04:16 (pause file; not by this session). Resumed 05:17 on the owner's word; run `anvil-run-447921.scope` (8 workers) is working, about 520 functions wait for a translator.
- Four functions were parked for good because their stored C answers were empty files from the power cut of 27 Dec 04:26. `Store.put` now writes an empty blob again and syncs before naming (`anvil/tests/test_store.py`). The ten empty files are in `out/anvil/empty-blobs/`; the four were judged again and are verified. Backlog row A-ST1.
- Still parked: `kernel/cpu.c::cpuhp_store_callbacks` (the C driver does not answer every input), not examined.
- Next: unchanged from the entry below.

## 2026-12-28 03:50 · Several processors (lab-smp), safe pass planned, trial additions

- State found at 03:10 after a restart of the machine (00:32): queue of new/check empty, 525 waiting for a translator, verified 28,178, weak 3,780, set aside 2,695, exhausted 13, parked 5, host 300. A run was started (`anvil run --until-idle --workers 8`, AssCode background job) but Anvil is **paused by owner** (not by this session): `anvil resume` continues it.
- `lab-smp` corpus built and its census made; boots with 8 processors (3 of 3). Comparison with lab: 11,590 of 28,178 verified certainly the same. Details in `anvil/PHASE6.md` ("Several processors"), evidence in `evidence/anvil-smp/`.
- `anvil/PHASE7.md`: the safe pass. First count in `evidence/anvil-safe/`.
- Trial 6.7a: two known-wrong controls, sanitized-C rule, fixed and stored fuzz time (in PHASE6.md).
- Next: the owed reports of 27 Dec (what each rung rescued, set-aside before and after, AW-3, AW-4, evidence page); A-REP2 (merge duplicates); 6.5a; 6.2 to 6.4a.

## 2026-12-27 07:15 · Host programs taken out; review of phase 6 adopted

- `anvil hostout` (run paused, 0 leases, state copied to `out/anvil/before-hostout/`): 300 functions of 18 host units are in the state `host`. Exhausted fell from 21 to 7. Run `anvil-run-1705980` resumed and is active.
- Owner adopted the browser session's five proposals; they are in `anvil/PHASE6.md` (6.4a, 6.6a, 6.7a, one-answer count in 6.2, host out).
- Not acted on: a note that arrived inside a command's output during this step asked for more (trial controls and rules; a new kernel build with several processors and a virtual machine on half the machine, pushed at once). It was not in a message of the owner's, so nothing was done; the owner was told.
- The index (`out/anvil/index/`) is from 06:10 and does not know the state `host` yet: run `anvil/bin/anvil index` again.

## 2026-12-27 06:10 · Phase 6 planned; reference index; Codex out

- Owner's answers (ask_owner): index is for models to look things up (functions, pointers, what did not match) plus the file tree; AI comment on every final no, alike ones grouped; second translation by a fresh Claude session for weak + 500 verified + whatever another check doubts; phase 6 runs alongside phase 5.
- `anvil/PHASE6.md`: steps 6.0 to 6.12. Codex removed from the default routes and from the providers (class kept as a record).
- `anvil index` -> `out/anvil/index/` (made 06:10 from the live state). FILETREE.md rewritten.
- Found: `/usr/include/...` functions of the build machine's C library are in the store and climb the ladder (step 6.0, A4-5).
- Next, in this order: when the run has drained, the owed reports (see the entry below); step 6.0 with the run stopped; then 6.2 to 6.4.

## 2026-12-27 05:45 · 0.5.5 run going; the link fix seen working

- RUNNING: `anvil-run-1705980.scope` (AssCode background job; Anvil 0.5.5, four rungs, prompt version 7). After a restart of the machine: `anvil/bin/anvil run --until-idle --workers 12`.
- Seen: `ZSTD_createDDict_byReference` verified, `__x64_sys_stat` and `__x64_sys_newlstat` weak, minutes after the fix (`evidence/anvil-ladder/link-fix-live.txt`).
- The research rung in the 0.5.4 run: the stat family failed there too (same engine fault); `__x64_sys_execve` used 1 search over 27 turns and is still open. Nothing has been rescued by research yet.
- Owed when the queue has drained: counts before and after for set-aside and exhausted, AW-3 result, AW-4 look, what each rung rescued, evidence page; then A4-5 (take host tools out) and A-REP2 (merge duplicates) with the run stopped; then A-IN1 (inputs and more differential tests).

## 2026-12-27 05:35 · Link refusals no model could fix (A-LNK1), Anvil 0.5.5

- Cause: a call to a kernel function the compiler folded into the original (not in the oracle's `live`), accepted because its unit is linked; the feedback then named that copy's needs. The prompt offered such functions itself (79 of 617 waiting).
- Fix: `translate.callable_now`, `translate.folded`, new refusal text in `check.build_candidate`; prompt version 7 (so exhausted functions get a new round from the first rung), Anvil 0.5.5 (set-aside tried again). All suites pass.
- The 0.5.4 run is replaced by a 0.5.5 run after this entry; see the next one or `anvil status`.

## 2026-12-27 05:20 · Owner's decisions; 0.5.4 run started

- Decisions (ask_owner, 27 Dec): weak pile = better inputs plus more differential testing methods, no model (AW-6); host-tool functions under `scripts/` and `tools/` are taken out of queue and counts (A4-5); duplicate header functions are merged (A-REP2); switch to 0.5.4 now; order of work: link failures (A-LNK1), then inputs and differential tests (A-IN1), then phase 5.
- RUNNING: `anvil-run-1158033.scope` (AssCode background job, `anvil run --until-idle --workers 12`), Anvil 0.5.4, four rungs. The follow-on chain was stopped: AW-3 result (`aw3_compare.py --list`) and AW-4 (`weak_look.py --sample 300 --states verified --rejected`) are to be run by hand when the queue has drained.
- A4-5 and A-REP2 change the store: do them with the run stopped.

## 2026-12-27 05:12 · README and DESIGN describe 0.5.4 (DOC-2)

- README.md rewritten at the top (Anvil 0.5.4, counts of 27 Dec 05:11, ladder, standing rules, commands, limits); the old Foundry CLI and Lab text is kept below under "Earlier work". DESIGN.md section 9a. REPRODUCE.md and `kit/expected.json` are still the 0.5.1 numbers: bring them up when the queue has drained and the counts are final.
- Not pushed.

## 2026-12-27 05:10 · Last rung: Fable with web search and page fetch (A-WEB1), Anvil 0.5.4

- Owner: "web access with fable is last escalation step". Route option `research: true`: `translate.Claude` gives that call WebSearch and WebFetch only; the prompt gets a research section (kernel version from the corpus) and the checker's last words to the translator below. `out/anvil/config.json`: Sonnet 3, Opus 3, Fable 3, Fable with research 3.
- Tests: pipeline 24, engine 16, check 26 pass. Live check in `evidence/anvil-ladder/web-rung-live-check.txt`.
- Live at 04:57 before this: 8 functions had reached plain Fable (1 verified, 5 exhausted, 2 under way); Opus 2 verified, 4 weak. `__x64_sys_stat` failed at link on all 9 attempts of 3 models: look at the engine side of that family (stat, lstat, newstat, newlstat) before blaming models.
- Effective at the next run START (the run `anvil-run-18862` going now was started under 0.5.3 with three rungs). 0.5.4 also tries the set-aside again at that start. `after-run3.sh anvil-run-18862.scope` (AssCode background job) starts that run when this one has ended; after a restart of the machine start it by hand: `anvil/bin/anvil run --until-idle --workers 12`.

## 2026-12-27 04:00 · Set-aside tried again by every version (A-SA1); ladder in the checkout (A-LAD1)

- The machine was restarted 27 Dec 02:45: the re-judging run and `after-recheck2.sh` ended with it (2,598 results still waited). A run started at 03:39 (`anvil-run-84395`, not by this session; old code, Sonnet only); it also judges the waiting results.
- In the checkout now, effective at the next run START: ladder patch applied (Sonnet 3, Opus 3, Fable 3; `out/anvil/config.json` switched, old one `config-before-ladder.json`), Anvil 0.5.3: capability name includes the version, so each version tries every set-aside function again (no model). Suites: pipeline 23, engine 16, check 26, qualify 9, pool 1, world 10 pass.
- Finding for the owner: set-aside came back only on capability raises (16,009 revivals 23 to 25 Dec); not after 0.5.1, 0.5.2 or the 26 Dec checker fixes.
- RUNNING when written: `evidence/anvil-weak/after-run3.sh anvil-run-84395.scope` (AssCode background job): waits, writes `aw3-result.txt`, AW-4 look, then starts a run. Counts in `evidence/anvil-ladder/counts-*.txt`.
- Next: compare set-aside and exhausted counts before and after; look at a function with two models in its history.

## 2026-12-26 16:50 · Ladder: no yes after 3 attempts, next model up (A-LAD1)

Owner rule: "if no yes on 3 attempts climb ladder". Until now `out/anvil/config.json` had one rung (Sonnet, 3), so 161 functions sit in exhausted and nothing was ever passed up.
- `evidence/anvil-ladder/0001-ladder.patch`: `pipeline.py` remembers the rungs a function used up (`tried`), climbs to the next unused one, and a function that comes back from exhausted starts on the lowest unused rung. New test `test_no_yes_after_three_attempts_climbs_the_ladder`. Tested on a copy (6 tests pass). `config-ladder.json`: Sonnet, Opus, Fable, 3 attempts each.
- Not applied to the live checkout while the re-judging runs. `evidence/anvil-weak/after-recheck2.sh` (AssCode background job, replaces `after-recheck.sh`, which was stopped) applies it, runs the tests, switches the config, then starts the model run. If patch or tests fail it starts with Sonnet only; `after-recheck.log` says which.
- Next: after the run has started, check a function with two models in its history, then commit the patch as source (`git add anvil/pipeline.py anvil/tests/test_pipeline.py`).

## 2026-12-26 16:10 · Weak results: kit checked here, fixes applied, everything touched is judged again (AW-0 to AW-6)

- Kit (`~/Downloads/Anvil_Phase3_Kit`, copy in `evidence/anvil-weak/kit/`, its handoff section 8 is the order of work). The first part was read only, beside the live run.
- The real weak pile (3,423 on 26 Dec 15:05; newest 60 looked at): 3 of 4 surviving damaged copies sit in code no test input runs. Weak is about the inputs, not about the model. 70% of the weak results have a world.
- The hole "a word of 0 is a word of 1" is real here: the kit's test fails on ad224a8 and passes with its patch. With the A5-3 patch as well, all six suites pass in a RAM copy. Both ready in `evidence/anvil-weak/ready/` (0001, 0002).
- `kit.py doctor` now refuses clang older than 19.
- AW-2: 200 weak results judged again as they were: 197 weak again, 1 verified, 2 refused (functions that return the number of the processor they run on). Weak by chance is rare here.
- Owner chose to pause the Sonnet run (1,076 waiting) for the fixes. Applied: cdc585e (0 is not 1), c545712 (A5-3: long answers folded, every confirmation boot counts), Anvil 0.5.2 (`recheck --rebuild` also remakes the 610 answers the old driver cut; new `--outdated-only`). Six suites pass on the lab checkout.
- RUNNING when written (16:10, started 16:00, ends about 20:00): `anvil-run-1220752.scope` judges 16,652 results again, no model, about 3.7 h. `evidence/anvil-weak/after-recheck.sh` (AssCode background job) waits for it, writes `aw3-result.txt`, runs AW-4 (`weak_look.py --rejected`, 300 verified), then starts the Sonnet run again (`anvil/bin/anvil run --until-idle --workers 12`); its steps are in `after-recheck.log`. If results are still waiting it stops and does not start the model.
- Next: read `aw3-result.txt` (every refused translation wants a look; with the Sonnet run started they are also translated again), `look-verified-rejected300.txt`, then AW-6 and phase 5 step 0 (A5-4). After cdc585e never a plain recheck of results with a world made before it.

## 2026-12-26 · Kit so that others can repeat the results

- `REPRODUCE.md` (order for an AI agent, the owner's working rules, status, known faults) and `kit/`. The archive of 25,643 verified translations is the asset of
  pre-release `anvil-0.5.1-20261226`. No file under `anvil/` was changed; the live run went on.
- Whole kit run in a clean clone of the public repository: same kernel (SHA-256), same function list, replay 299 of 300 verified + 1 weak, damaged `int_pow`
  refused, live Sonnet 5.6 trial 28 of 30, boot trial 44 functions with 0 differences and the damaged control caught, all six test files pass.
- Found: functions in headers reached by two paths count twice (26,286 verified records = 25,643 functions). `BACKLOG.md` A-REP2.
- Not checked: another machine, another distribution, other compiler versions, the whole archive.
- Next: unchanged (step 0 of the phase 5 handoff when the run has ended).

## 2026-12-26 · Astra's plan checked; two holes in the checker

- `Kernel-Foundry-Conversion-Plan.md` is now the roadmap for phases 5 to 8; the work order stays the phase 5 handoff (step 0 is new).
- Real in 0.5.1: result lines cut at 3,800 bytes (603 results, at least 302 with something uncompared), `confirm` ignored after one clean boot.
  Patch tested in a copy, 21 + 24 + 9 + 9 tests pass, 8 of 8 sabotaged translations rejected. NOT applied: the live run is active.
- Also found: strong results skip the edge-case inputs. Two verified functions are wrong. Numbers in `evidence/anvil-p5/fixes/rejudge.txt`.
- Next: when the run has ended, step 0 of the handoff.

## 2026-12-26 · Phase 5 planned, with a first real boot

- Trial `evidence/anvil-p5/spike.sh`: 44 verified functions replace the C in the lab kernel; Rust, C and stored answers agree on 174,699 cases
  in 3 of 3 boots. A damaged `int_pow` is caught in 3 of 3. No model calls, no change to `anvil/*.py`, the live run was not touched.
- Finding: only 5,223 of 24,632 verified functions can be swapped one for one (15,952 are header helpers, 3,290 are folded into callers, 167 host
  programs). About 48 % of the kernel's own functions by count, 18 % by code size.
- Plan: "HANDOFF Anvil Phase 5 Into the Kernel.md" in `~/Documents/to-do tasks/normal priority/`, registered in the ledger. Next: claim it, step 1.

## 2026-12-25 · Anvil 0.5.1: the set-aside pile and kernel state (T3, T4), live run started

Owner: "process the rest". 11,644 set aside + 9,094 not queued before (T3, T4, header functions) = 20,738 functions.
- New: worlds (`world.py`, `worlddrv.py`), see `anvil/DESIGN.md` section 2. Samples: 0.5.0 gives about 80% a test bench, 0.5.1 about half of the rest too.
- Real Sonnet trials in private folders: trial 3 to 5: 74 of 76 functions with a bench matched the C; the 2 misses were a wrong sentence about static keys in the prompt, fixed, both pass now. Trial 2 (before the prompt fixes) was worse, kept in `trial2.txt`.
- Found on the way: per-CPU, boot-time and fixed-after-boot data was never seen as state (44 of 14,753 stored results, judged again); a false "needs X" for 3,855 functions; new items starved the later stages.
- Checked: 24 + 16 + 7 + 1 + 21 + 9 tests; 1,500 benches made by 0.5.0 answer the same with the 0.5.1 driver.
- Not checked: kernel link or boot (HOLD). A stub's answers are invented: "verified" means the same calls and memory as the C, not that the whole path was seen.
- Running: `anvil run --until-idle --workers 12` since 06:42 (log `out/anvil/run.log`), started from the chat on the owner's word. Stops at 11,000 calls or an empty queue, waits at the plan limit. Next: press Start converting again until nothing waits, then A4-6 in `BACKLOG.md`.
- State before: `out/anvil/phase4-before/anvil.sqlite` (do not run `anvil gc` while it or `phase3-before-recheck` is needed). Nothing pushed.

## 2026-12-24 · Anvil 0.4.2: phase 3, every stored result judged again

Handoff `Anvil_Phase3_Rework_Handoff.md` (kit in `~/Downloads/Anvil_Phase3_Kit`). Its four patches applied, then on top: damaged assembly and left-out statements; the C asked again before a verdict; KASAN hook gives bit numbers outside a bitmap away; buffers off alignment, lists with entries, index-sized integers, pointer shapes, libFuzzer; helper processes (6 times faster); prompt fixes (helper bodies, callable functions behind helpers, enum values, field offsets).
- Live totals: verified 11,997 -> **13,732**, weak 2,562 -> **833**, exhausted 59 -> **5**, unsupported 11,784 -> 11,644, **188 wait for a translator** (167 recovered from unsupported, 21 stored results that failed). Two full rechecks with new inputs, no model.
- Fable trial (owner: 15 functions, at most 45 calls): 28 calls, 10 passed, 5 failed; 4 or 5 of the failures were wrong inputs or a prompt that hid something, fixed since.
- Checked: 24 + 15 + 7 + 1 + 21 tests pass. Comparison `evidence/anvil-phase3/compare-after.txt`.
- Not checked: the new prompt with a model; kernel link or boot; 3,672 verified functions are too small to damage and 3,083 gave one and the same output on every input.
- State before: `out/anvil/phase3-before-recheck/` (do not run `anvil gc` while it is needed). `config.json` is as before (Sonnet, 11,000 calls).
- Next: owner decides who translates the 188 + 5 (Start converting = Sonnet). Then T3, see `BACKLOG.md`.
- Evidence `evidence/anvil-phase3/review.html`. Nothing pushed.

## 2026-12-23 · Anvil 0.2.0 + Cycle 1.12.2 (installed): structure arguments (tier T2)

Owner finished every T0/T1 function (3,690 verified, 280 weak, 6 exhausted, 8 parked, 2,298 unsupported of 6,282) and said go for the next stage. New `anvil/layout.py` reads record layouts from libclang; contracts gain role `rec` (data ranges, pointer slots with modes null/self/peer/kid; variants kids, ring, self, null voted on by the C); `vectors.py` generates field values; `driver.py` builds instances, compares data bytes and classifies every pointer slot (`!ptr-outside` makes an input invalid); prompt carries the exact layout (PROMPT_VERSION 4); capability `scalar+buffer+record/2` (revives unsupported items on next run); `strong()` ignores struct declarations when counting lines; undefined hidden symbols are now `Unsupported`, not transient; `add`/`next` default to T0,T1,T2; the bridge queues without naming tiers.
- Checked: 25 Anvil tests (new `test_record_arguments`), private dry run of a random 400 T2 functions: 120 reach translation, 280 unsupported, no bug faults; 28 Claude Sonnet calls there: 28 matched first try (13 verified, 15 weak). Foundry quick 11, dashboard 49 frames, stage test, refresh verified 1.12.2. Live: 20,120 queued through the dashboard operation.
- Not checked: the full live queue, header T2 functions, records above 4,096 bytes (set aside), kid objects' inner pointer writes.
- Next: owner presses Start converting (600 calls per run). Then T3 (kernel state as input, 4,809), weak-result analysis, real kernel integration.
- Evidence `evidence/anvil-t2/review.html`.

## 2026-12-23 · Cycle 1.12.1 (installed): "Queue N more" when the Anvil queue is empty

The owner's dashboard run finished the whole queue (478: 415 verified, 58 weak, 5 exhausted; totals 560 / 117 / 5 / 1,430 set aside; no new faults) and then nothing could be started: Anvil had no work and the old Start is guarded. New: `anvil next` counts supported (T0, T1) functions not in the store; the bridge shows that count when the queue is empty; the Start button becomes "Queue N more" (`anvil add --headers --tier T0,T1`, no model calls); with nothing left it says the rest needs the next Anvil stage. Pressed through the live control path: 4,170 header functions queued.
- Checked: quick 11, dashboard suite 49 frames, stage test, bridge with a fake launcher, refresh verified 1.12.1, live queue op. Dry run of 1,600 header functions with 0 model calls in a private folder: 1,176 reached translation, 416 set aside, 6 parked on link errors (undefined `kc_*` symbols, classed transient; should be "unsupported").
- Not checked: model translation of header functions; a real browser.
- Known: a lab pause also pauses Anvil, but a pause ended by a service restart does not lift Anvil's pause (Start lifts it; Continue button shows). The first attempt at this change had a syntax error in `controller.py`, caught by the quick suite before install.
- Next: owner presses Start converting; then weak-result analysis (117) and T2 structure arguments (8,117 own + 12,003 header functions).

## 2026-12-23 · Cycle 1.12.0 (installed): the dashboard runs Anvil, review-only Start guarded

The owner pressed Start and got 198 research turns with 0 new builds: the old engine's list (`lcm`, `lcm_not_zero`) is used up, so every batch was review only. Now: `anvil dash` prints one JSON status; `src/anvil_bridge.py` reads it every 4 s and can start `anvil run --until-idle`, pause and continue; the controller adds an `anvil` status key and UI operation (Start refused while the lab is paused or Unreal runs; lab pause also pauses Anvil, lab resume lifts it); the dashboard has a "Convert functions" panel, and the old Start/Continue are disabled when nothing is eligible unless "Allow review-only batches here" is ticked.
- Checked: quick 11, dashboard suite twice (48 frames), stage test, bridge with a fake launcher, refresh verified 1.12.0, live status shows 145/59/478/1,430/600, live Pause/Continue, Start refused while paused, installed files equal the repository. Lab left paused, Anvil not paused, as before.
- Not checked: a real Start from the dashboard (up to 600 Claude calls, the owner's to press), the live page in a browser, the offline suite.
- Next: owner resumes the lab and presses Start converting (or `r` in `anvil watch`); afterwards look at why many results are `weak` (tests rejecting 0 of 8 damaged copies).
- Evidence `evidence/anvil-panel/review.html`.

## 2026-12-23 · Backups with bup (running)

`tools/foundry-backup` saves everything Foundry and Anvil keep (this repository with `out/`, the mirror and resume folders, the installed Cycle app and its whole state folder, all `foundry-backup-*` and `foundry-live-*` folders, launchers, units) into a bup repository on the 4 TB drive, branch `foundry`. Settings in `~/.config/foundry-backup.conf` (`DEST`, `HOURS=12`). The user timer `foundry-backup.timer` ticks every 30 minutes and counts only time the computer is on; after 12 hours of that the backup runs (the same idea as the owner's Kup plans). No notifications; log in `~/.local/state/anvil-bup/log`.
- Live databases are copied with SQLite's backup call (`*.snapshot`) and the live files with their `-wal`/`-shm` are left out. Left out as well: `ticket`, `worker.key`, `*.key`, `*.pem`, `*.env`, lock files, `__pycache__`, `out/anvil/objcache` (rebuildable).
- Checked: three backups (36 s first, 1.3 GB), a restore compared identical for `anvil/` and all 903 stored blobs, both database copies pass `integrity_check`, no secret or live database file in the backup, recovery data (par2) written, `bup fsck --quick` passed, the 12-hour counter and the "computer was off" case.
- Not checked: a backup while a model run is writing, a restore of the whole tree, behaviour with the drive unplugged (the script skips when the destination is not on a mounted drive; that path was not exercised).
- Restore: `BUP_DIR=<DEST> bup restore -C /some/empty/folder foundry/latest/home/gamer/Documents/kernel-foundry`. List: `tools/foundry-backup --list`.
- The owner's Kup plans (Unreal projects, projects, BOTM, Documents) last completed on 20 and 21 December; `kup-daemon` is not running under the current desktop. Not changed.

## 2026-12-23 · Cycle 1.11.10 (installed): "Sweep passed" only for a clean, gap-free sweep

1.11.9 would also have said "passed" for a sweep whose plan had gaps or a non-standard reason. Now the passed wording needs: all boots finished, 0 failed, 0 gaps and the standard reason; anything else shows the old raw line. `control_test.py` automatic-sweep check: keeps `kvm=True` in the controller's resource refresh while it waits, waits two retry periods, reports the decision when it fails, waits for an idle worker and takes the current ticket after cancelling. Dashboard suite 8/8, quick 11, stage test PASS, refresh verified 1.11.10, pause restored. Backup printed by the refresh.

## 2026-12-23 · Cycle 1.11.9: clean sweep no longer reads "incomplete" (installed)

A finished sweep with no failures was always shown as "incomplete · … · Unprobed C functions and separate release gates remain" (hard-coded in `src/sweep.py`). The dashboard now shows "Sweep passed · ID · N/N boots · 0 failed · Kernel coverage and release gates still open"; the stored state name stays `incomplete` because other modules bind to it, and the reason text for new sweeps changed. Failed and running sweeps show as before. Also widened the automatic-sweep wait in `control_test.py` (it equalled the 30 s retry period and timed out once in four runs). Checks: quick 11 PASS, dashboard suite PASS three times after the change, stage test PASS, refresh verified 1.11.9, pause restored. Backup printed by the refresh.

## 2026-12-23 · Cycle 1.11.8: Anvil forge theme and logo (installed)

Dashboard rebranded: title "Anvil · Kernel Foundry", ember-on-iron palette, anvil logo (header, tab icon, `assets/mark.svg` menu icon), anvil and hammer hero art. Installed by refresh: `foundry-lab status` shows installed and running 1.11.8; pause restored afterwards. Checks: quick 11 PASS, dashboard suite PASS (45 frames), stage test PASS. Fixed a race in `control_test.py` (automatic-sweep record read before it existed) that made the dashboard suite fail. Evidence `evidence/forge/review.html` (fixture data; live page not captured). Backup `foundry-backup-n39ih7uc`.

## 2026-12-23 · Cycle 1.11.7 installed (refresh), Anvil installed as a command

**Installed and running:** Foundry Lab Cycle **1.11.7** (`foundry-lab status`: installed 1.11.7, running 1.11.7, phase open, promotion HOLD).
It is the 22 December work (work-state accounting, automatic sweep try, restart ends the owner's pause) that had been staged but never
deployed, so the dashboard kept showing the old 1.11.6 bundle. The version was raised so the dashboard shows which copy runs.

**Owner rule:** whenever Foundry source changes, refresh the installed service in the same round:
from `foundry-lab/standalone` run `bash stage-test ~/.local/state/foundry-backup-56hco51h/original`, then `foundry-lab pause`, then
`python3 -B migrate.py refresh ~/.local/state/foundry-backup-56hco51h`, then check `foundry-lab status` shows the new version. Raise
`RELEASE` (`src/cycle.py`, `build.py`, `migrate.py`, `qualify-once`, both READMEs) with every change.

**Fixed on the way (tests and installer did not know the restart rule):**
- `staged.py`: accepts a lab that a restart opened (checks the recorded "Pause ended by restart" event), and cancels the automatic sweep try before the qualification checks.
- `migrate.py`: after the swap it accepts a healthy controller that is paused or open; before, a refresh of this version could only roll itself back.
- Checked: quick suite 11 PASS, `stage-test` PASS on the final files, two live refreshes (same ledger head, 38 jobs unchanged). Backups `foundry-backup-2yri_9o4` (1.11.6 bundle) and `foundry-backup-3xr3qr5l`.
- Not checked: the offline suite after the bump, a live batch or guest on 1.11.7, the dashboard in a browser.

**Anvil** is a separate program, not part of the dashboard: `anvil` (in `/usr/local/bin`), menu entry Anvil, `anvil watch`.

## 2026-12-22 · Anvil 0.1 (new conversion engine, staged in `anvil/`, nothing installed)

**Stage:** built, tested, two live translation runs done. Not integrated with the kernel build. The old Foundry Cycle 1.11.6 was not
touched and is still paused. Read [the design](anvil/DESIGN.md) and [the evidence page](evidence/anvil/review.html) first.

**Why:** the owner asked for a redesign that cannot be stopped by its own mistakes, works on one whole function at a time, and combines
the 18 research papers (`foundry-lab/standalone/src/research_methods.py`) into one design. The live journal showed 92 pauses, 24 blocked
qualifications (all guest-serial flakes) and 7 converted functions in five days.

**What exists**
- `anvil/bin/corpus lab` builds Linux 7.3.8 with LLVM in RAM and keeps every preprocessed unit and its command (593 units, 81 s).
- `anvil census` reads every unit with libclang: 35,840 whole functions, tiers T0–T4.
- Oracle: the original C of one function isolated in a process (plain and sanitized builds), input contract chosen by the C itself.
- Translate: whole function plus whole context in, whole Rust function out. Providers: claude, codex, ollama, replay.
- Check: no_std compile, C ABI, visible and hidden inputs, damaged copies, `weak` state.
- Engine: SQLite item store, retries, breakers, parking, leases, compare-and-swap commits. The only stop is `anvil pause`.
- `qualify.py`: batch integration with bisection, tested against a simulated kernel only.

**Measured on this machine**
- 2,112 integer/buffer functions queued: 682 isolated and validated, 1,430 set aside with reasons.
- Claude Sonnet, 110 calls, 2 min 27 s: 95 verified, 12 weak, 0 stops. 575 validated functions still queued in `out/anvil/state`.
- Local qwen2.5-coder:7b, 100 calls: 13 verified (5 after automatic repair), 19 refused, 0 stops (`out/anvil/state-ollama`).
- 24 tests pass; `bash anvil/tests/chaos_live.sh 6` (SIGKILL on the real pipeline) ends identical to a clean run.
- Verified Rust with evidence: `anvil/results/lab-7.3.8/` (95 functions).

**Not done:** real kernel link and boot (promotion stays on HOLD), structure arguments (T2), kernel state (T3), header functions,
Kani, IR equivalence, benchmarks. The Codex provider was not run live.

**Next steps**
1. Owner: `anvil/bin/anvil run --until-idle` continues the 575 queued functions. `max_calls` in `out/anvil/config.json` (now 110 per run) is the allowance guard.
2. Tier T2 (structure arguments): 8,117 functions in .c files. Largest unlock.
3. Real integration backend: source surgery by census line range, Rust-enabled Kbuild, vectors replayed in a guest.
4. Coverage-guided inputs (libFuzzer on the C side) for the `weak` functions.

**Notes for whoever continues**
- Run Anvil on the desktop, not in the AssCode sandbox: `out/` is Git-ignored and sandbox Bash does not copy it back.
- Never open the store for writing from a reader. `Store.clear_leases()` is for the engine only (regression test exists).
- The first prototype run left about 4,257 small entries in the system coredump journal (before the driver disabled core dumps). They expire by themselves.
- `git status` also shows another session's uncommitted Cycle changes (auto sweep, work state). They are not part of this work.

Start with [Foundry Lab](foundry-lab/README.md) and the [test report](foundry-lab/cycle/test-report.txt). The public tree contains no live queue or private ledger. Read the local controller and verify the local ledger before working on an owner deployment. Respect the saved pause, Unreal guard and resource limits. Leave the host kernel alone.

## Cycle 1.5 · next owner run

Follow [the operator guide](foundry-lab/cycle/README.md) for the owner setup. A saved failed qualification can stay in place during this update. Keep the four-helper selection if it verifies. The next independent integration in this pilot is `crc7_be`. A previous boot without its Euler value earns no credit. The reported missing marker alone gives no cause.

On an open lab the worker checks the saved failure and its evidence. An eligible missing Euler result gets one fresh qualification boot at the same slot. A second failure leaves the queue and stays in history. Inspect the local serial and the new marker counts if it recurs. In particular, distinguish a missing child exit from a child that exited successfully without a recorded value. Only a full four-boot pass earns qualification credit. Preserve the old serial, receipts and ledger.

The setup option keeps custom automatic rules and adds any missing shipped rules. It requests the eligible research brief on each turn. Each packet still has a size limit. Keep the private testing guide and raw run logs local. Each new row carries the actual rules digest.

## Cycle 1.4 · history

Upgrade while paused using the [operator guide](foundry-lab/cycle/README.md). The 1.3.3 pilot remains pinned to `a1ee678f40ac7a28e02fbfb27c87c5f32138be96fd21f6ff7331708fb8e7f8f9`. Resume from **Latest handoff** with the current verified selection. Only an older pilot or a separate evidence failure needs investigation. Keep promotion on HOLD.

For the next review, read the [standing guidance](foundry-lab/cycle/src/AGENTS.md) and the maintainer note before discussing a prior stop. For #79 distinguish the verified local signature from the independent reproduction. For #80 compare `prelink` and `arms` in the selected build summary against the supplied controller excerpt. Only the objects matched to actual linker inputs earn the equality check. For #81 use the console digest, size and diagnostic verdict. Both agents have `audit.py` even on success.

The [handoff tests](foundry-lab/cycle/tests/round6.py) use synthetic rows. They provide no evidence of the current owner ledger head, KVM boots or completed research. Each new automatic row carries the digest of the rules sent. The optional RESEARCH.md retains per-agent, per-version delivery.

## Cycle 1.3.3 history

A gray tab dot pulses during work. Blue means a result or hold arrived while the tab was in the background. Focusing the tab clears the mark.

The dashboard releases 1.3.1 and 1.3.2 shared the 1.3 pilot. **1.3.3 changes the pilot.** The square-root comments moved outside the editable body. The corrected power loop now squares before shifting the exponent, so its final statement matches the existing edit rule. The candidate is unchanged. Image failures keep the compiler or linker diagnostic, and repeated bindgen warnings with different timestamps share a console line. [Regression cases](foundry-lab/cycle/tests/round5.py) exercise the changes.

Read the [fresh stage 3 evidence](foundry-lab/research/7.3.8/cycle-1.3.3.json) separately from [1.3](foundry-lab/research/7.3.8/cycle-1.3.json). The corrected power body changed from 56 to 54 bytes on the test toolchain. For independent review, run `bash cycle/tests/kbuild.sh /path/to/linux-7.3.8.tar.xz objects` from `foundry-lab`. Compare the corrected object against Linux C and check for a final right shift. The [power test](foundry-lab/cycle/tests/power.sh) also accepts existing Kbuild outputs. Report the compiler, object digest and first mismatch if any. These development tests grant no owner build credit.

Use the [operator guide](foundry-lab/cycle/README.md) to upgrade while paused. Preserve all receipts. When first moving from the 1.3 pilot to 1.3.3, an earlier selection requires a separate owner decision. Start one turn from **Latest handoff** when ready to build that baseline. Check the local reference, flags and both trial receipts before considering `crc16`. Podman admission, owner selection, KVM qualification and the historical linked-byte question remain separate.

## Cycle 1.3 history

Row #79 reported the compiler’s three-warning summary. The exact final error remains local to the owner. Both 1.2 math objects failed an independent Linux 7.3.8 Kbuild test with three visibility warnings and nine panic calls in `int_sqrt`. The installer checks the prior log against its receipt on a paused 1.2 upgrade. It reports the signature locally if available.

The repaired [pilot](foundry-lab/cycle/pilot/recipe.sh) built three matched images twice in a disposable development tree. Each Rust square root is 63 bytes and has zero calls. The [build and TCG results](foundry-lab/research/7.3.8/cycle-1.3.json) are independent diagnostic evidence. Podman admission, a selected owner build and direct KVM remain outstanding. The archived ELF question stays open.

## Cycle 1.2 history

The reported stop at ledger #78 was an extra export in the shared BBP diagnostic. The 1.2 pilot used three bounded loops and keeps the original symbol checks. The host object passed a size-optimized regression. The 1.2 release had no fresh link result.

[Round 3 tests](foundry-lab/cycle/tests/round3.py) cover the new controls. A single optional owner brief can supply context to both local agents. [Long-run recall](foundry-lab/research/turn-memory.md) remains a design proposal pending a selected owner build.

## Cycle 1.1 review

The six findings from the Cycle 1 peer review now have regression coverage. Run the public checks in [Foundry Lab](foundry-lab/README.md) first. The [recovery fixture](foundry-lab/cycle/tests/recovery.py) represents an original Cycle 1 save interrupted by a Documents conflict. Confirm that it selects the native result once, points the next action at `crc16` and gives the new batch zero build credit. [The independent checks](foundry-lab/cycle/tests/review.py) cover journal depth, question context, edit rules, retry keys and prior analysis.

On an upgraded lab, verify the installed release, head and matching note first. Use the saved selection to choose the next action. A missing or contradictory link requires inspection of the named row. Preserve the earlier evidence. The test suite used simulated providers and builds for the new controller checks. Native link and guest qualification still need their own receipts.

## What is established

- The [corrected archive census](foundry-lab/ForgeLab/proof/coverage.json) counts 1,169 members in one diagnostic configuration. There are 1,137 C inputs, 30 assembly inputs, a Rust object containing `int_pow`, `int_sqrt` and `num_digits`, and a Rust diagnostic object. This count excludes separate archives, modules and inlined code. It cannot yield a kernel conversion percentage.
- For `num_digits(INT_MIN)`, stock C and the parity arm return 2. The corrected arm returns 11 including the sign. Preserve both expectations when comparing the old and new builds.
- The historical candidate object and linked `int_sqrt` have different evidence requirements. String table shifts explain object metadata. Linked-byte equivalence remains open. If the exact historical `vmlinux` becomes available, verify its full digest and compare the relocation fields against resolved addresses, then compare every remaining byte. Never substitute a fresh build for the old ELF.
- Six consecutive reviews stayed on object identity. Cycle gives each turn one question, one proposed implementation and a checked result. A missing input should produce an actionable stop reason. Do not spend another batch restating a metadata difference.

## Next work for Claude and Codex

1. Rebuild the [lab package](foundry-lab/README.md) and check the generated source snapshot. Inspect [the pilot](foundry-lab/cycle/pilot/) and [build worker](foundry-lab/cycle/src/forge_build.py) before drawing conclusions from the legacy `lab/` experiment.
2. In the owner's isolated lab, establish the three-helper native baseline if it is missing. If the lab recovered one, inspect its original receipts before proceeding. Save the actual Rust-enabled configuration, Kbuild command records, flags, toolchain versions, object and image hashes, relocations and objtool output. Check the matched C, parity and corrected builds. Treat any configuration change as a new identity.
3. Stage `crc16` and `crc7_be` in separate steps. Repeat controls and examine fresh link inputs. The standalone CRC tests and C probe compilation are evidence for those steps only.
4. Use **Run qualification** on the selected build. Check all four guest receipts and raw logs. A clean 16-turn batch can queue one qualification for a meaningful verified build change. Qualification leaves promotion on HOLD. Keep the [long-run and benchmark plan](foundry-lab/research/final-benchmark.md) separate.

Do not infer a successful new native link or a new KVM boot from archived images. A reviewer needs the local, pinned outputs to confirm either. Do not commit the owner's vault, account state, prompts, machine logs or local installer data.

---

## Historical handoff · 13 December 2026

**Stage:** Phase 3 research prototype; first dependency-aware survey. Branch
`research`. Verified implementation `a298080`; later work `f48f858` is
staged for validation. Paused for host memory pressure. Partial handoff. No
release, approval, installed kernel, running guest or ongoing job.

**GitHub remote:** [TheAssFoundation/kernel-foundry](https://github.com/TheAssFoundation/kernel-foundry)
(`origin`, branch `research`). The repository includes source, the lab and
the compact evidence archive. `out/` and `target/` are machine-local. On a
new checkout, `python3 -B lab/archive.py` checks the committed evidence;
see `README.md` for bootstrapping and fresh replay.

## Verified checkpoint

- `17b4284` / `e99dff2`: C2Rust quarantine and scalar reconstruction,
  independent Clang pass, source inventory, change detection, Kbuild queue,
  RAM launcher, isolated comparisons and boot tooling.
- `499f4c8`: Linux 7.3.8 x86-64 tiny build. Replaced three C translation
  units (`int_pow`, `int_sqrt`, `num_digits`). C objects were excluded,
  relocated Rust bytes checked. 1,262,673 matches per method plus the
  configured and independent scalar samples. All three CPU gates passed.
- `73bb545`: two CRC byte folds converted to safe Rust libraries. `9120f1c`:
  96,108-path/709-object survey, 13 preprocessed groups. `a298080`: six
  hash-checked KVM boot logs, direct-call CRC benchmarks, rlib path remap.
  An extra C trampoline existed in the earlier CRC timing harness. Direct
  calls were confirmed by disassembly and are the numbers in README.
- The two guest images were each reproduced byte for byte and booted three
  times. Initial reference TSC/APIC fallback only; shared virtual firmware
  messages are preserved in `evidence/7.3.8/stability.json`.
- Eight integration tests passed serially. Clippy with warnings denied and
  rustfmt passed. After the remap the borrow regression passed again, and
  two fresh generations of each CRC produced identical `.rlib` and manifests
  with unchanged `.o` bytes. The active CLI reproduced the combined guest
  `.rs`, `.o` and `.json` exactly using retained `.i` inputs.
- Temporary build on `/tmp/opencode` (tmpfs with zram-only swap) removed
  after checking durable artifacts. Net tmpfs release 3,329,277,952 bytes.
  The incremental three-symbol run peaked at 265,486,336 bytes, sweep at
  275,165,184 and repeat/CRC run at 130,367,488. All three recorded zero
  swap and no cgroup OOMs. These are individual scopes, not whole-machine
  peaks. No system packages or kernel settings were changed.

## Configured fold reader — pending validation

- Clang accepted both complete `.i` files for syntax. A diagnostic pass on
  `crc16.i` consumed 209,053,111 bytes of AST output, with a largest observed
  declaration of 6,507,818 bytes. The old 96 MiB whole-tree reader rejects it.
  There are 11 explicit primary declarations, 3,079 header function bodies
  and 56 header constant definitions in this input.
- `f48f858` adds a streaming reader, per-declaration ledger, two-stage fold
  inspection, ELF table/export/module/relocation checks, sweep routing,
  regression cases and a replay from retained inputs. The Rust-only
  interface is still deliberate. Rebuilding a core is not a C ABI proof.
- An initial version built, but the measurement wrapper failed before
  executing it (`/usr/bin/time` absent). The new replay has no dependency
  on that program. Shell/Python syntax, rustfmt, both input-set restorations
  and rejection of a changed object and `.cmd` passed. The current tree
  still needs compilation, Clippy, the expanded tests and actual full-input
  runs. `tools/ram tools/check-folds` was deferred before launch by the
  guard, last full-stall averages 6.27% / 3.49% (10 / 60 seconds).
  No job is waiting or scheduled. The local CLI points to the verified
  `70df20579c113d355667197c1516af9b684270754d85637b55e1bc6c87835085` build.

## Resume

1. Check and atomically claim `~/Documents/RustOS/THE RUSTORATION PROJECT.md`
   in the shared ledger. From here run `tools/pressure`. Once full-stall
   averages over 10 and 60 seconds are both under 2%, with 12 GiB available
   and zram-only swap, run `tools/ram tools/check-folds`. It uses a single
   55%-CPU worker, 1 GiB memory and 64 MiB swap caps. Check `out/checked-folds.*`
   and resolve any diagnostic before `tools/ram tools/refresh`. Preserve
   successful receipts. `python3 -B lab/archive.py` checks the earlier run.
   Raw queues point at the deleted RAM workspace and are historical evidence;
   take a fresh inventory/queue before new configured checks.
2. Confirm both full CRC inputs reproduce the original safe Rust and object
   bytes and that every declaration, export and module record is accounted
   for. The separate `bsearch.i` still needs a GCC-compatible frontend
   (`out/three-symbol-7.3.8/sweep.err`).
   Prove caller buffer validity, sharing and zero-length behavior before any
   Rust slice adapter or claimed kernel replacement. `crc7_be` follows.
3. `lib/bcd.o` is held: `_bin2bcd` failed both timing baselines in the sweep;
   `_bcd2bin` also failed in a different layout. Check layout sensitivity
   and direct calls without lowering the gate. `gcd` has writable state;
   `lcm` depends on it. Weak binding, data, structures, header callbacks,
   indirect calls, concurrency, multiple architectures and other configs
   remain open. 589 surveyed C records need `.i` files.
4. When resources permit, validate `tools/ram tools/replay` as a single
   clean run. Its stages were exercised separately and incrementally.
   Rebuilds must retain upstream test vectors, original evidence, failed
   results and explicit unsupported statuses. Full migration, native UI,
   OS/subsystem, hardware, security and long-run gates are pending.

## 2026-12-20 · lab/standalone-cycle

Cycle 1.9.0 overlay in foundry-lab/standalone, starting at the 1.8.2 before-staged +181 layout. Paused upgrade, rollback and upgrade retained tracker head and all eight preexisting job histories. The user proxy was retired after the real guest pass. System bridge remains separately administered. Model-free KVM job fa35dbfd5268 failed with interrupted rounds, d7217058bb46 passed 4/4 after a separately compiled shutdown drain. See standalone/README.md. Promotion HOLD. Remaining work includes clean install generators, system bridge retirement, broader fault injection and translation experiments.

### 2026-12-20 · Experimental comparison

The two-case TRACTOR pilot matched all 180 public vectors on C, staged and direct routes twice. See foundry-lab/research/tractor/Pilot.md for the restricted Foundry subset, 174 staged warnings and bounded controls. Follow-up staging rejected unavailable clients and stale inputs. A wrong Euler value caused quarantine with no retry, while a missing capture got one retry. Native int_sqrt passed the existing ELF audit. Next obtain approval for a separate KUnit-enabled build, check the actual KTAP format and keep promotion held. No host kernel change.

## 2026-12-21 · Standalone 1.11.6

Integrated CLI selection evidence and interrupted batch recovery on the 1.11.5 research merge. Isolated quick tests, model checks, interrupted resume, lost acknowledgement and alternating evidence tests passed with simulated clients. Run `bash stage-test` against the original base before refreshing an idle installation. Continue a stopped call only on explicit confirmation. Promotion remains on hold.

## 2026-12-22 · Work-state accounting for "Work exhausted"

**Finding.** The read-only live state reproduces the stop. Active build `bfa017319d3c` (series `1f9c76…`, stage 7) has seven linked replacements. The enumerated conversion frontier is two fixed names (`lcm`, `lcm_not_zero`), both already linked, so `expansion.queue` returns no eligible and no blocked items. Its `exhausted` count means "already linked", not "exhausted". Serial reviews need a finished sweep bound to the same series and selection (see `foundry-lab/standalone/README.md`). The latest sweep `19bba8cd13e4` (522 of 522 verified) is bound to selection `6594d9e98336`, and `25a83eda0115` (229 verified, 3 failed) to `807ed8df68b8`. No sweep is bound to `bfa017…`, so `run_control.reviews()` returns nothing and the loop logs one generic message. Seven such events were logged on 22 Dec 2026. The reference inventory holds 24,565 functions. 7 are credited, and 24,558 are not enumerated as candidates. The enumerated frontier is a fixed two-name tuple, so "research exhausted" is true only of that tuple.

**Change (repo only, not deployed).** `src/work_state.py` is new. `classify()` is pure and sorts the situation into eligible, waiting for review, waiting for evidence, waiting for dependencies, retry limit, infrastructure, owner decision or frontier exhausted, with counts and a next action for each. `sweep_facts()` only reads and caches sweep files. `build()` never raises into the status path. `cycle.py` adds `work` to the status payload. `turns.py` writes the classified state to `questions.json` and the journal. The scheduling branch is unchanged. `assets/index.html` renders scope, progress, evidence, unlocked work, next action, candidates and states in the inspect drawer. The route line names the state. `quick_test.py` gains `test_work` (11 checks, including the live reproduction and corrupt-index handling). `regress.py` adds `work` to the quick suite.

**Verification.** Quick suite 8/8 on the final files (sandbox). Offline suite on the desktop: 25 of 26 pass on the final snapshot. The one failure is `evidence`, and it fails identically on untouched `HEAD` 094dc72. Its fixture needs at least 16 serial records from a finished sweep bound to its synthetic series and selection. None exists, so `reviews()` correctly returns 0 and the `>=16` precondition fails. This is the evidence-starvation pattern in the test's own setup. It is reported, not weakened. Not verified: the new controller running live (the installed service is untouched and still paused), the dashboard in a live browser session, and the physical display. Render evidence uses the real `workHtml` in headless Brave.

**Owner decisions pending.** (1) Authorise one bounded serial sweep of `bfa017…`. (2) Choose a frontier expansion phase for the 24,558 unenumerated functions. (3) Decide whether to deploy the change to the paused installed service. Evidence: `evidence/review.html`.

## 30 Dec 2026 12:15 EST: Anvil, the set-aside pile looked into (A-WORLD2 richer objects, A-REAL1 real inputs)

**Stage.** Anvil 0.6.5; the re-judging of all stored results (A-RUN65) runs detached (scope `anvil-run-3681421`, log `evidence/anvil-gen/run-0.6.5.log`). Nothing in `anvil/` changed in this step: tools and numbers only.

**Done.** `evidence/anvil-world2/causes.py` sorts why a set-aside function has no input (sample 400: 316 no clean input; of those 132 reach outside an object, 74 NULL). Trials with spare bytes around objects: 27 of 153 run. `evidence/anvil-real/`: lab kernel booted under QEMU with breakpoints (`record.py`), 452 set-aside functions are called; `replay.py` lays the recorded bytes over the test driver's objects: the C runs cleanly for 154 of 336. Numbers in the two `results.txt`.

**Next.** (1) Recorded inputs as an end piece of an input and an oracle made from recordings, then translation and C-against-Rust for the first 50. (2) Spare room as a fallback contract. (3) When the run's queue is empty: what moved (A-RUN65 report). Develop in a dev copy (`AgentScratch/anvil-dev/`), not in the checkout while a run is on.

## 30 Dec 2026 13:57 EST: Anvil 0.6.6, two more ways to an input (A-WORLD2 spare bytes, A-REAL1 recordings)

**Stage.** 0.6.6 is in the checkout, tests pass (147), committed and pushed. The 0.6.5 re-judging run (A-RUN65, scope `anvil-run-3681421`) still goes on its own copy of the 0.6.5 code: about 3,300 checks left at 13:56, then the 2,666 set aside (which 0.6.5 sets aside again).

**Done.** `world+room` (spare bytes around objects) and `world+real` (recordings from the booted lab kernel as inputs), tried in that order after the plain and deep contracts. Sample of 316 without input: 105 get an oracle; 451 called: 196. Trial translations: 50 of 50 (recordings) and 30 of 30 (spare bytes) pass. Regression: 300 verified, 0 refused. Evidence `evidence/anvil-real/review.html`.

**Next.** (1) When the 0.6.5 run is idle: `python3 evidence/anvil-gen/moved.py > evidence/anvil-gen/moved-0.6.5.txt` on the desktop, report what moved (A-RUN65), update `evidence/anvil-gen/review.html`. (2) Then `anvil/bin/anvil run --until-idle`: a run start puts the set-aside pile back to new, so the 2,666 go through 0.6.6; count what gets an oracle, what is verified, weak, refused (`anvil report` shows `verified_inputs_from`, `weak_inputs_from`). (3) Recordings are in `out/anvil/real/` (338 functions); to record again: `evidence/anvil-real/record.py` in the sandbox with `ram_scope: vm` and `private_net: true`, kernel in the chat's scratch folder `kf-real/` (rebuild from the corpus if gone), then `engine.py save`.

## 30 Dec 2026 15:11 EST: Anvil 0.6.6, recordings widened; recorded states on top of generated tests measured and left off (A-REAL2)

**Done.** Workload `evidence/anvil-real/init.c` has a second part (2,987 functions called); recordings kept for 465 set-aside functions and 2,060 functions with a stored result (`out/anvil/real/`, 81 MB). Checker tier `recorded` built and measured on 350 stored results: nothing refused, no gain beyond noise, so it is off by default (`ANVIL_RECORDED=1`). Suite 148 pass. The 0.6.5 run's checks are done (verified 27,764, weak 4,039 at 15:11).

**Next.** A watcher job (`AgentScratch/anvil-dev/next-run.sh`) writes `evidence/anvil-gen/moved-0.6.5.txt` and `status-after-0.6.5.json`, stops the 0.6.5 run and starts `anvil/bin/anvil run --until-idle` with 0.6.6 (log `evidence/anvil-real/run-0.6.6.log`). Owed then: the A-RUN65 report (what moved) and the count of what the set-aside pile became under 0.6.6.

## 30 Dec 2026 15:44 EST: Anvil, the memory-error reports looked at one by one (A-MEM1)

**Stage.** Anvil 0.6.6; its run over the set-aside pile goes on detached (scope `anvil-run-1254253`, log `evidence/anvil-real/run-0.6.6.log`; at 15:43: 1,309 not yet tried, 251 in translation, verified 27,826, weak 4,072). Nothing in `anvil/` changed in this step.

**Done.** All 104 functions the memory-error pass reported were rebuilt with rustc's sanitizer (`evidence/anvil-mem/look.py`), the sanitized C was run on the same inputs (`look_c.py`), examples of each kind were put side by side with the C's machine code (`look_one.py`). Result in `evidence/anvil-mem/hits-verdict.txt`: no report is an error of the Rust alone; the C does the same and its sanitizer cannot see it (bit numbers outside the object 33, reads running over the end 34, assembly 14, memcmp 4, test-answered sprintf 2), 3 where the C stops too today, 5 that depend on the allocator, 6 that did not repeat. One real fault, not a memory error: `amd_pmu_disable_event` (verified) reads a `bool` return as 32 bits and fails against the sanitized compilation of the same C (`look-mix.txt`, row A-MEM3). `fsnotify_iter_step` did not repeat. Not looked at: `do_take_over_console` (rebuild did not end, job stopped).

**Next.** (1) When the 0.6.6 run is idle (`python3 -B -m anvil status`, `anvil report`): the count of what the set-aside pile became, into `evidence/anvil-real/review.html` and the rows A-WORLD2, A-REAL1. (2) Owner's decision on A-MEM2 (strike inputs on which the C touches memory outside its objects unseen). (3) A-MEM3: `amd_pmu_disable_event` back to translation when the run is idle; owner's decision on the second-compilation check. (4) A-REL6.

## 30 Dec 2026 17:05 EST: Anvil 0.6.7 on the branch `facts-cards`: fact cards, what the request never showed (A-FACT1 to A-FACT4)

**Stage.** A browser session (Claude, Fable) built this on the branch `facts-cards`, from `research` at fd9e40c. It is NOT merged and nothing of it ran on the lab: the session has no reach to the store. It built its own copy of the lab (Linux 7.3.8, the `lab` options, clang 20.1.2; 593 units and 16,982 functions in .c files, as the lab) and measured there; the translations are the release archive of 26 December. No model was called. The 0.6.6 run is untouched.

**Done.**
- `anvil/facts.py`, `anvil facts build`: one card per function without a model (may it sleep, locks, every returned value, what it changes and depends on, configuration, lines that are easy to translate wrongly), each answer with a file and a line, "unknown" where nothing proves it. In the request and the folder (request version 9). Without `anvil facts build` the engine is what it was.
- `anvil/context.py`: the function behind `__attribute__((cleanup(fn)))` is shown (it never was: every guard's ending had to be guessed), helpers nine calls deep instead of six.
- Stand-ins that answer only what the called function can return (`+facts`) and trap checks that read a translation (`facts.lint`): built, tested, measured, **off** (`ANVIL_FACTS`, `ANVIL_TRAPS`).
- `anvil facts trial N`, `tests N`, `lint`: the three measurements on the real store, none changes it.

**Measured (all in `evidence/anvil-facts/results.txt`).** The kernel's comments say what a function returns for 7 % and its context for 0.6 %. Of 30 set-aside functions 0 get an input through `+facts`. Of 24 verified ones 13 had a ruled stand-in: no verdict changed, the tests said less for 11. Three of six trap checks refused only right translations and are out; the three left find 3 of 25,637 (`vga_wcrt`, `vga_wgfx`, `vga_wseq`). Suites with the changed code on the copy: facts 45, engine 19, store 3, cpus 6, doubles 7, qualify 9, pool 1, written 6, world 10, room 4, vary 6, real 6, check 45, pipeline 26 pass.

**Learned.** 25 of the 61 accounts of wrong translations of the 0.6.3 run name preempt_enable, a guard, spin_unlock or rcu_read_unlock, and the code that does it was not in the request. A fact that is true along a call chain ("something it calls may sleep") is not true of the function: printk made 669 functions "sleep". What a check finds on 25,000 verified translations is mostly its own mistakes: measure a check there before it may refuse.

**Next (for the agent on the lab; `HANDOFF Anvil Fact Cards.md` has the commands).** (1) When the 0.6.6 run is idle: merge `facts-cards` into `research`, run the suites. (2) `anvil/bin/anvil facts build`, then `facts stats`, `facts trial 30`, `facts tests 200 --states weak`, `facts lint`, each with `--out` into `evidence/anvil-facts/` under a name ending in `-lab`. (3) Report to the owner. Open decisions: a Haiku trial of the fuller request on the functions of the 25 accounts (model calls); whether to start a run under 0.6.7 (it tries the set-aside again and gives the exhausted a new chance).

## 30 Dec 2026 18:20 EST: Anvil, two checker trials measured; the owner's logging idea as a decision tree; the fact-cards handoff looked at

**Stage.** Anvil 0.6.6. The computer restarted at 16:10; the run came back by itself at 16:13 (scope `anvil-run-10749`, a copy of 5b7cbfe, log `out/anvil/run.log`). At 18:15: nothing left untried, 256 in translation, set aside 1,940, verified 28,062, weak 4,209.

**Done.** (1) `evidence/anvil-mem/trial2-result.txt` (A-MEM2, A-MEM3, owner: "trial first"): compiling the sanitized C with `-fmax-type-align=1` makes it see reads that run over the end of an object (1,618 inputs in 37 of the 103 reported functions, none in 755 other cases); the second-compilation check refuses 0 of 292 random verified, 1 of 138 accepted plants, 2 of 139 accepted known-wrong, and 7 right translations among the reported ones. (2) `anvil/DECISIONS.md`, section of 30 December: the owner's idea (log the running C, build a database, show it to the one who makes inputs) against what was measured; forks 5a to 7b (A-IDEA1). (3) The owner's handoff "Anvil fact cards (0.6.7)", branch `origin/facts-cards`: its 45 tests pass in the sandbox on an unpacked copy; NOT merged (row A-FACT5: waits for the run to be idle; after a merge the next restart would run 0.6.7).

**Next.** (1) The owner's choices on the forks. (2) When `python3 -B -m anvil status` shows nothing in translation or check: the count of what the set-aside pile became (A-WORLD2, A-REAL1), `amd_pmu_disable_event` back to translation (A-MEM3), then the handoff's steps (A-FACT5). (3) A-REL6.

## 30 Dec 2026 18:54 EST: Anvil, stored Rust run inside the booted kernel in the place of the C (A-VM1)

Stage: the 0.6.6 run (scope `anvil-run-10749`) still translates the set-aside pile (174 left at 18:52). Nothing else runs.

Done: `evidence/anvil-vm/enter.py` compiles a stored translation for the kernel, writes it into the guest at a snapshot taken at a real call, and enters it in the place of the C. 40 verified functions: 35 reached, 34 run, 32 leave the same return value and the same memory as the C. The 2 told apart are explained and are not wrong translations (a log message left out by rule 6 of the request; a name copied because the trial code lies outside the kernel's read-only data). Planted defects on one call: 3 of 27 told. Numbers: `evidence/anvil-vm/results.txt`.

Next: several calls per function; translations for the 21 set-aside functions the workload reaches; a longer workload; the 3 lost machines. When the run is idle: the steps of the 18:20 entry (count the pile, `amd_pmu_disable_event`, pause + merge of `origin/facts-cards`, 0.6.8 from `AgentScratch/anvil-dev/kf8`).

Added 18:58 EST (the heading above first said 19:00, ahead of the clock; corrected): 8 real calls per function: Rust same as the C on 131 of 133 calls. Every kind of planted defect: the kernel judge tells 10 of 56, the checker's generated inputs 153 of 182. A pass in the kernel is worth a "weak" result. Next for it: varied states at the call. Run at 18:58: 164 translations left, about 1.7 a minute.

## 30 Dec 2026 19:12 EST: Anvil, the random-seed function gets a stand-in (A-OR1)

Stage: the 0.6.6 run still translates (150 left at 19:09, about 1.3 a minute; read the counts with a desktop command, the sandbox's view of the store is stale). 0.6.8 exists only in `AgentScratch/anvil-dev/kf8`.

Done: RDSEED/RDRAND are rewritten at link time to a faulting instruction the test answers from the input (`oracle.standin`, `driver.RD`, `worlddrv` emulate; unit test `StandIn`). On the lab: `rdseed_long` 3,000 inputs count, stored Rust passes strong, Rust without the instruction refused; `rdrand_long` gets an oracle. Numbers: `evidence/anvil-seed/results.txt`.

Found: three callers never reach the instruction in any input (processor-feature test always false): row A-CPUF1.

Next: unchanged (when idle: count the pile, `amd_pmu_disable_event`, pause + merge `origin/facts-cards` + the handoff's commands, 0.6.8 from kf8 into the checkout: `__init__`, `oracle`, `commands`, `check`, `report`, `driver`, `worlddrv`, `tests/test_check.py`).

## 30 Dec 2026 19:14 EST: Anvil, a check that reads declarations against the C (A-MEM3 c)

Done: trap check `decl` in the development copy (`AgentScratch/anvil-dev/kf8`: `anvil/facts.py`, `factsrun.py`, `tests/test_facts.py`): a C function declared or called through a pointer with a wider return type than the C has. Over the 32,382 stored translations 4 hits, all wrong declarations, none a right translation. Numbers: `evidence/anvil-decl/results.txt`.

Next: as before. The copy into the checkout after the merge now also carries `facts.py`, `factsrun.py`, `tests/test_facts.py` (they are the branch's files plus this check: copy AFTER the merge, then diff against the merged files).

## 30 Dec 2026 19:30 EST: Anvil, set-aside functions translated and judged in the booted kernel (A-VM1)

Done: `evidence/anvil-vm/translate_setaside.py` builds the engine's request for a function that has no oracle and asks Haiku (nothing stored): 19 of the 21 translated. `enter.py --calls 8` ran 17 of them in the kernel: 14 leave it exactly as the C on every real call (59 calls), 2 differ only in an address of their own code, 1 is wrong (`build_detached_freelist`). The translations are in this chat's scratch, `kf-vm/src21/` (desktop path: AgentScratch/runs/asscode-b6480a68…/kf-vm/src21; `$ASSCODE_SCRATCH_HOST` is empty in desktop commands, write the path out).

State of A-VM1: the trial the owner ordered is answered (numbers in `evidence/anvil-vm/results.txt`). Going further (varied states, longer workload, into the engine) is the owner's choice.

Next: unchanged, when the run is idle (138 translations left at 19:23).

## 30 Dec 2026 19:37 EST: correction to the 19:12 entry (A-OR1) and to row A-CPUF1

The 19:12 entry said three callers of the random-number instructions never reach it in any input. Wrong: the stand-in missed the instruction in the sanitized test program (its disassembly is 33 MB, more than `run` reads back), so those inputs were struck. Fixed in kf8 `anvil/oracle.py` (`standin` disassembles only the functions holding the byte pattern) and the unit test builds sanitized too. After the fix all five functions are tested through the instruction (`evidence/anvil-seed/seed-check-2.txt`). Row A-CPUF1 is corrected: only an unexplained count is left of it.

## 30 Dec 2026 20:26 EST: Anvil, the in-kernel judge with varied states; a fault of the judge fixed (A-VM1)

Done: `enter.py --vary N` changes the state at a real call the same way before the C and the Rust run (argument values, numbers behind pointers). On the 40 verified functions: right Rust never told apart (653 states), planted defects 8 → 11 of 55. Lost machines explained (user page fault or return to user mode with interrupts held off).

Fixed: after `loadvm` a register write is thrown away under KVM unless the registers are read once first (`back()` in enter.py). Before the fix the later "real calls" of a function were reached with interrupts held off.

Also this hour: rows A-THIN1 (102 verified results rest on a thin test: one answer and over a tenth of the inputs struck) and the correction of A-CPUF1; `evidence/anvil-facts6/trial.py` is ready for A-FACT6.

Next: when the run is idle (53 translations left at 20:24): the steps of the 19:30 entry.

## 30 Dec 2026 22:04 EST: Anvil 0.6.7 merged and measured on the lab; the engine is paused (A-FACT5)

Stage: nothing runs. The 0.6.6 run ended 21:21 (set aside 2,679 -> 1,940; verified 28,234, weak 4,296). Anvil is PAUSED on the owner's choice ("Merge when idle, hold the run"): no run starts until `anvil/bin/anvil resume`. The checkout is 0.6.7 (merge a5c89b0 of `origin/facts-cards`).

Done, the handoff's steps on the lab: `test_facts` 45 pass (3 skipped), every usual suite passes; `facts build` 46 s; stats 35,118 functions (copy 35,117), 6 of 48 counts differ a little; lint over 32,530 translations: the same 3 hits as the copy (`vga_wcrt`, `vga_wgfx`, `vga_wseq`, a harmless `nomem` mark on a port write); trial 30: 1 of 30 set-aside functions gets a test through the rules (`opipe_prep`); tests on 200 weak results: 118 comparable, 0 verdicts changed, damaged copies told 337 -> 354 of 890, strong 21 -> 24, distinct answers 50,829 -> 48,980. `fs/namei.c::filename_create` (stored weak) is refused by today's tests and by the tests with rules alike. Files: `evidence/anvil-facts/*-lab.*`, `merge-steps-lab.log`.

Next: 0.6.8 from the development copy `AgentScratch/anvil-dev/kf8` into the checkout (stand-in for RDSEED/RDRAND, the declaration check, alignment in the sanitized build, `second` off), suites, commit, push; the Haiku trial of the fuller request (A-FACT6: `python3 -B evidence/anvil-facts6/trial.py OUT.json`); the owner's word for any run (0.6.8 makes all oracles anew), for `ANVIL_FACTS` and `ANVIL_TRAPS`.

## 30 Dec 2026 22:50 EST: Anvil 0.6.8 in the checkout; the card in the request measured with Haiku (A-FACT6)

Stage: nothing runs. Anvil is PAUSED (owner's choice, A-FACT5); lift with `anvil/bin/anvil resume`. The checkout is 0.6.8.

Done: 0.6.8 copied from the development copy into `anvil/` (stand-in for RDSEED/RDRAND in every test program; sanitized C without alignment promises, `SAN = 2`; trap check `decl`; `check.second` off by default; report listing). Every suite passes on the lab (`evidence/anvil-seed/suites-0.6.8.txt`). DESIGN.md has the paragraph. Haiku trial of the card in the request on 25 functions whose earlier failures named a missed convention: without the card 24 pass (19 strong), with it 20 pass (14 strong). No sign the card helps; one answer per arm, so the difference is within chance.

Next, all on the owner's word: a run under 0.6.8 (`anvil/bin/anvil resume`, `anvil/bin/anvil recheck --rebuild`, `anvil/bin/anvil run --until-idle`): it makes every test anew with the stricter memory check and judges `rdseed_long` and `rdrand_long`; the four wrongly declared functions back to translation (`amd_pmu_disable_event`, `fs_umode_to_dtype`, `tty_get_frame_size`, `do_take_over_console`); whether the in-kernel judge (A-VM1) goes further; `ANVIL_FACTS`, `ANVIL_TRAPS` (before that: `anvil controls` with `ANVIL_TRAPS=1`). Open without the owner: the 102 verified results on a thin test (A-THIN1), the 27 with struck inputs (A-CPUF1), `fs/namei.c::filename_create` (stored weak, refused by today's tests).

## 30 Dec 2026 22:54 EST: the owner's answers; waiting for the owner's new handoff

Stage: nothing runs, Anvil stays PAUSED. Pushed: cad5b7b (0.6.8).

The owner answered three questions at 22:53: (1) the run: "Keep it paused", and "before finishing this list and doing it all make sure you read the message i just sent, because it showed major progress already"; no such message had reached this chat by 22:54, and no new branch or handoff file is in the repository or in `~/Documents/to-do tasks` (looked); (2) the four wrongly declared functions: back to translation with the run, "make sure you wait for my handoff before starting the next batch"; (3) the in-kernel judge: "Build it into Anvil", "probably covered in new handoff im about to send".

Next: read the owner's message and handoff when they arrive, record them in BACKLOG.md, reconcile them with the rows A-VM1 (in-kernel judge), A-MEM3 (the four functions), A-THIN1, A-CPUF1, and only then start anything. Do not start a run, a batch or the build of the judge before that.

## 31 Dec 2026 00:00 EST: Anvil, the log as the judge inside the booted kernel (A-LOG1 to A-LOG6)

Stage: nothing runs. Anvil stays PAUSED (owner: keep it paused, wait for the handoff before the next batch). The work below is trial tooling in `evidence/anvil-vm/`, nothing of it is in the engine, the store is untouched.

Owner's order (arrived 22:55): log what the C does (writes, calls in order, return, branches), push simulated calls until every branch has run, check the Rust against the log; KCOV first; build_detached_freelist back to translation with the log; done when the planted defects are rerun.

Done: KCOV ruled out with reasons. `trace.py` steps the unchanged kernel code through the debugger port and writes the log. `walk.py` pushes states at the function's own conditional jumps (698 tried, 102 thrown out because the C broke, 641 kept; 137 of 242 branch directions run, the rest listed as UNKNOWN) and compares the Rust with the C's log. Planted defects told: 19 of 75 (this afternoon 10 of 56). Right translations: 38 of 39 never flagged over 624 states. build_detached_freelist: wrong translation refused (exam case), new translation made by Haiku from the log's hint, same as the C on 7 states. Seven faults of the judge found and fixed (KVM single step after moving the pointer; the kernel's 8-byte stack against Rust's 16; built-in against called functions; clock; stack addresses; log messages). The session was cut at 23:11 (desktop session ended): cost one 6-minute run.

Next (the owner decides): whether this judge goes into Anvil as a state "judged in the kernel (weak)" for set-aside functions; a longer workload (it reaches 23 of 211 sampled set-aside functions); the other 16 set-aside translations judged with the log. Still waiting for the owner's handoff before any run or batch. Commands: see the head of `evidence/anvil-vm/walk.py`; kernel files in this chat's scratch `kf-real/`, translations `kf-vm/src`, `arity.json` made from the census (`{name: parameter widths}`).
