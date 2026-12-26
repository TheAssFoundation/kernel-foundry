# Kernel Foundry | C-to-Rust roadmap (phases 5 to 8)

**The Ass Foundation · Anvil and Foundry Lab · 26 December 2026**  
Written by Astra from the public 0.2.0 sources · Checked against the live 0.5.1 checkout and corrected by Claude the same day · Promotion remains **HOLD**  
Astra's original, unchanged: `evidence/anvil-p5/conversion-plan-astra-original.md`

## Which part belongs to which phase

This file is the long road. The work order for the next step is one file only: `HANDOFF Anvil Phase 5 Into the Kernel.md` in
`~/Documents/to-do tasks/normal priority/`. Where the two differ, the work order wins.

| Phase | Goal | Sections here |
|---|---|---|
| 4 (running) | First pass over every function | 2, only the "current pass" |
| **5 (next)** | Verified functions run in a booted lab kernel; the boots find the bad ones | 1 (mostly done), 3, 4 |
| 6 | Recover the leftovers: unsupported, weak, exhausted, quarantined | 2, "decide what to unlock first" and the difficult cases |
| 7 | Bigger targets: multicore, modules, the real Mesmerize / Arch config, upstream updates | 5 |
| 8 | 168-hour campaign, then refactoring, hardening, bare metal comparison | 6 |

Section 7 (dashboard and ledger) grows along with each phase.

## What the check against 0.5.1 changed

| Claim | Result |
|---|---|
| `confirm=2` qualifies after one boot | **True, still in 0.5.1.** A bad function that passed its first boot by luck was qualified. Fix and two tests ready |
| Effect records leave out pointer fields of large records | **True, and it reached live results.** 603 stored results have cut-off lines; in at least 302 (290 verified) something was not compared. Six sabotaged translations were accepted. With the fix, all 8 tried are rejected and the stored ones still pass. 22 of the 302 are swappable |
| One header helper with two expansions is stored once | **True, but small.** 21 of 18,086 differ between files after compiler noise is removed; 2 of them verified. List: `evidence/anvil-p5/header-variants.json` |
| The 344 definitions missing from the queue are unexplained | **Explained.** All 344 belong to host programs (`scripts/`, `arch/x86/tools`, generated code), left out on purpose |
| The endurance loop checks every 30 s and may idle in between | **True by reading.** It belongs to the older lab; matters in phase 8 |
| Put `int_sqrt` through a real kernel | **Done**, with 43 others, `_bcd2bin` and `_bin2bcd` included: 174,699 cases, 0 differences, 3 of 3 boots. Still missing: the substitution control |
| 68.9% verified as the measure | **Misleading.** Only 5,223 of 24,632 verified functions can be swapped one for one: about 48% of the kernel's own functions by count, 18% by size |

**Found while checking:** two verified functions are wrong. Results that catch all damaged copies skip the extra edge-case inputs. With those
inputs on, 1 of the 603, 1 of 220 older and 0 of 220 newer results fail (`evidence/anvil-p5/fixes/rejudge.txt`). Phase 5 step 0 judges
everything swappable again before any of it goes into a kernel.

Fixes: `evidence/anvil-p5/fixes/`. They wait for the live run to end, because its helpers re-read those files.

## The next run

Keep the active conversion run going. In a separate workspace, reconcile the queue with the actual build, find the shared causes behind the failures, and put one existing Anvil translation through a real kernel caller. These three jobs can overlap. None requires throwing away a verified function. (Of the three, the inventory is mostly done and the first functions have run in a kernel; see the table above.)

**First demonstration** (phase 5, step 1; the comparison is done, the substitution control is not). Take the exact Anvil version of `int_sqrt` if the local build still includes it. Build a C reference and a Rust candidate from the same inputs, establish which body the caller used, and compare the results in a disposable VM. Deliberately substitute a different same-named body in a negative control. The evidence checker must reject the substitution even when both implementations return the correct answers.

**End goal.** Convert every C implementation in the declared target, preserve Linux compatibility, and make the conversion repeatable when upstream changes. A working mixed image is a useful checkpoint. Keep every remaining C implementation on the backlog until it is replaced or the owner explicitly changes scope. Track architecture assembly, build tools and generated glue separately.

### Where the numbers stand

| Observation (live, 26 December, about 01:45) | What it tells us |
|---|---|
| Queue: 24,887 verified + 2,376 weak + 91 exhausted + 2,732 unsupported + 5,410 waiting = **35,496** | The first pass. The run is still going, so refresh all of them together. |
| Census: 35,840 definitions | The 344 not queued are host programs. |
| Swappable one for one: 5,223 of 24,632 verified (01:20) | The number phase 5 works on. 15,952 are header helpers, 3,290 are folded into callers or dropped, 167 are host programs. |

Keep the earned verified count. The owner’s criterion is exact C parity for the tested contract, including observable effects. Runtime belongs in a separate report. The roughly 5,400 waiting describe first-pass work. The rest of the conversion also includes weak matches, failed qualifications, omitted variants and any new targets introduced by a wider build.

## 1. Establish one trustworthy inventory (phase 5, mostly done)

Read the active checkout’s rules, outstanding task ledger, SESSION, FILETREE, Anvil design and local Phase 3–4 handoffs. Reconcile earlier unfinished work. Record the active executable and service identity, Git revision and local modifications, corpus, configuration, live worker and pause state. Since 26 December the newer work exists only on the owner's machine: public GitHub ends at [Anvil 0.2.0 and Cycle 1.12.2](https://github.com/TheAssFoundation/kernel-foundry/tree/c3bd6de83d5992e38283af694636b45db0aabc51). Use the newer local implementation where it differs.

1. Take a consistent SQLite snapshot through the supported backup path. Pin every referenced blob against collection, copy the referenced oracles, Rust bodies and history, then verify the copy in isolation. Never open the production ledger with a writer just to count work. Preserve pending changes and active leases.
2. Join the compiler census to queue rows, result hashes, compiler commands, object lists, link maps and the selected image. Account for preprocessing skips, parser diagnostics, unqueued definitions, duplicate names, discarded objects, headers, modules and generated sources. Give every discrepancy a reason and a next action.
3. Keep a stable source identity plus a build-specific variant identity. Include the expanded body, signature, effective types and layouts, relevant flags, macro/configuration dependencies, private helpers and consuming translation units. A source line helps locate a definition. It cannot establish equivalence.
4. Compare the old and new inventories by identity. Partition the differences into added, disappeared, changed, merged, split, unqueued and unresolved. Preserve paths back to earlier receipts. If the old inventory is unavailable, report the difference as unresolved.
5. Record a manifest for the pinned **unmodified C control** and an equivalent control with the integration machinery enabled but no Rust replacements. Run both through the same probes. This catches changes introduced by the test harness or build configuration itself.

A dashboard refresh should answer three separate questions. How many functions passed the lab? Which original implementations have been replaced in this image or module set? Which of those paths did the guest exercise and compare? Use a stable denominator per question and show explicit gaps. Do not quietly change percentages when expanding scope.

## 2. Finish the current pass and recover the remainder (phases 4 and 6)

Use Anvil’s existing durable queue. Work on **one entire function with its required context**. Include original and preprocessed source, compiler-derived types and layouts, referenced constants, full private helpers, external signatures, caller assumptions and relevant build settings. Treat mutually dependent functions as a group when they cannot be expressed or tested separately. Preserve individual results within each group.

| Current outcome | Next useful action | When to spend another model call |
|---|---|---|
| Waiting | Prepare and validate the C oracle, then translate ready items. Let independent items proceed while blocked resources recover. | A complete, supported translation task is ready. |
| Verified | Pin source, Rust, oracle and test evidence. Queue eligible groups for integration without regenerating them. | Only after a changed contract or a demonstrated failure needs new code. |
| Weak | Keep the Rust body. Strengthen valid inputs and negative controls, then replay the same body against C. | Only if a stronger test exposes a genuine mismatch. |
| Unsupported | Group failures by missing capability, dependency or environment. Build and test one shared solution, then retry affected items. | Once the oracle can express the missing behavior. |
| Exhausted | Preserve every attempt. Inspect the last concrete failure and the first diverging outcome. | When new context, a new repair strategy or an approved provider route gives it a real new chance. |
| Parked | Reproduce timeouts, worker faults or resource issues independently. Respect the existing retry policy and circuit breakers. | Infrastructure recovery alone should cost zero translation calls. |

### Decide what to unlock first

Build a reverse dependency index. For each distinct blocker show the number of direct failures, the number of additional callers it could unblock, one representative case, and a reproducible check. Rank by **distinct affected items** and effort. Keep overlapping groups from double-counting potential gains. Recompute after each successful change.

Pick one high-impact group. Test the proposed fix on a representative success, a case that previously failed, and a deliberately wrong candidate. Requeue only the affected identities. Measure actual movement into verified and integration, then repeat. If nothing material changed, leave the failure parked with its evidence.

A newly converted helper can simplify a caller. It cannot supply a missing C reference, real kernel state or a device. Preserve the independent C oracle even when an equivalent Rust helper is ready.

### Give difficult cases the right test environment

| Case | Conversion and validation strategy |
|---|---|
| Weak parsers and codecs | Start from valid structured samples and controlled malformed cases. Exercise success, partial input, failure and boundary paths. The public design’s Zstandard example matched thousands of calls while never receiving a valid frame. |
| Structures and pointer graphs | Construct legal empty, singleton, shared and linked arrangements using actual layouts. Compare each reachable defined field, changed memory range and pointer target as object plus offset. Track inner writes, nulls and aliasing. An unobserved effect remains a coverage gap. |
| Globals, static locals and per-CPU data | Snapshot controlled state before each call and compare state transitions across sequences. Restore between arms. Move real task, scheduler, interrupt and per-CPU dependencies into kernel context when a host fixture cannot represent them faithfully. |
| Callbacks, dispatch tables and recursion | Record callback identity, arguments, order, side effects and result. Preserve calling conventions and the legal set of targets. Translate mutually dependent definitions together and exercise them through callers. |
| Headers, macros and inline functions | Group matching expanded variants and retain their consumer list. Rebuild each affected consumer. Preserve evaluation counts, short-circuiting and linkage. Prove inline substitutions at the caller when no standalone symbol survives. |
| Assembly, hardware and synchronization | Keep a narrow explicit interface while converting the surrounding C. Exercise real kernel primitives and legal concurrent outcomes. Track device-specific paths awaiting appropriate hardware independently from the CPU-only VM campaign. |

## 3. Keep the parity decision independent (phase 5)

The model proposes code. The checker decides. Reuse the existing oracle and strength checks after reviewing local changes against the following requirements.

- Run identical defined cases from equivalent initial state. Compare return values, full relevant written bytes, unchanged regions, pointer relationships, global changes, errors, callback effects and required terminal conditions. For concurrent code compare permitted outcomes and invariants. Preserve the reason for every excluded C case.
- Check output cardinality, case identity, completion and record length before comparison. Reject missing, duplicate, extra or truncated records. Keep hashes for indexing and fast screening. For exact byte claims, compare canonical, defined data directly in the worker. Preserve compact receipts and the exact first difference.
- Preserve hidden cases outside provider feedback. Add fresh independent cases after repair. Track valid visible and valid hidden cases separately. An exhaustively enumerated finite domain may legitimately have no unseen inputs. Document its coverage.
- Ensure intentionally wrong code and a deliberately changed expected result are rejected. Record meaningful mutant detection, unsupported mutations and survivors. Retain weak classification if evidence remains weak. No formatting-only change may raise test strength.
- Keep parity and correctness fixes separate. Preserve surprising defined behavior now, file a focused regression case and address intentional changes in the later correctness pass. Report invalid C inputs, unknown semantics and unmodeled effects separately.
- Keep replay and integration usable offline with providers disabled. Check-only jobs must never silently consume translation allowance.

## 4. Build the first integrated Anvil image (phase 5)

A working trial backend is in `evidence/anvil-p5/spike.sh`; phase 5 step 1 turns it into the real one. The public [qualifier](https://github.com/TheAssFoundation/kernel-foundry/blob/c3bd6de83d5992e38283af694636b45db0aabc51/anvil/qualify.py) supplies scheduling and bisection logic. Its tests use simulation; the claim "2,000 functions in under 20 boots" relied on the missing confirmation. With two clean boots each it is 24. Reuse the existing lab’s Kbuild, object audit, serial and VM facilities.

### First four demonstrations

| Order | Candidate | Evidence required |
|---|---|---|
| 1 | `int_sqrt` | Distinguish the older pilot body from the Anvil body. Exercise zero, one, perfect squares, adjacent values and the width limit through a real caller. Record the precise selected implementation. |
| 2 | `_bcd2bin` and `_bin2bcd` | Exercise a complete two-function unit if present. Replay all 256 byte inputs for the former and its own wider contract for the latter. Retain the older timing concerns separately. |
| 3 | `sigqueue_dequeue_pending` or a comparable eligible record helper | Run valid list operations with the required caller state and locking. Check every affected link, signal bits and neighboring objects after the call. |
| 4 | A header helper with two distinct expansions and a module caller | Demonstrate variant isolation, consumer rebuilds and module resolution. Use separate examples if one helper cannot cover both. |

These are proposed pilots. Prefer equivalent locally verified and reachable functions if the configuration excludes a named example. Start with one before scaling up. Keep the high-impact memory primitives for a dedicated integration batch. Check that compiler-generated calls cannot redirect an implementation back to itself or silently select the original architecture-specific implementation.

### Per-batch procedure

1. Produce a reversible patch in a disposable copy. Replace the intended definition or redirect the specific call path without removing unrelated members of a shared C object. Preserve exports, visibility, section attributes, initialization order and module interfaces. Compile using the target kernel’s actual flags. Never link a host test shim into the candidate.
2. Confirm the selected source and dependency hashes, generated object, symbol ownership, relocations and final image or module. Inspect optimized call sites where aliases, inlining or alternate implementations apply. Detect accidental fallback to C. Record any deliberate residual C path.
3. Run matched C and candidate VM probes. Use internal kernel tests for private behavior and system-level tests for visible interfaces. Bind guest records to the image, initramfs, boot ID, case IDs and input set. Independently parse the raw records. Require evidence of the changed path and the expected result.
4. Grow independent batches after clean trials. On failure, rerun the same known-good base. If the base also fails, diagnose the environment or baseline before blaming a candidate. Otherwise bisect by dependency group. Test combinations where individual halves pass. Keep independently successful groups and the smallest reproducible failing set.
5. Rebuild the combined selection from clean outputs. Recheck the entire linked manifest and exercise the combined image. Preserve the previous good candidate, failure evidence and exact rollback steps. A successful boot alone earns boot credit.

## 5. Expand the build without restarting the project (phase 7)

| Build | Question to answer |
|---|---|
| Existing lab profile | Can the exact verified bodies replace the corresponding original code in the current reference image? |
| Multicore VM profile | Do they still match with SMP, simultaneous tasks, scheduler pressure and per-CPU state? Confirm the guest actually brings multiple CPUs online. |
| Module-enabled profile | Do built-ins and modules agree on symbols, versions where enabled, layouts, lifecycle and unload/reload behavior where supported? Build the full matching module set. |
| Intended Mesmerize / Arch configuration | Which extra source files, expanded variants, drivers and runtime paths enter the target? Generate the delta and validate the same replacements against the new configuration. |

The public [corpus recipe](https://github.com/TheAssFoundation/kernel-foundry/blob/c3bd6de83d5992e38283af694636b45db0aabc51/anvil/bin/corpus#L43-L56) disables SMP and modules in the lab profile. Its defconfig path disables modules too. Inspect the resolved local configurations before adding profiles. Reuse matching source candidates, then replay affected checks under the new conditions. Keep scope changes visible. Never switch off hardware support merely to raise the conversion percentage.

### Make future updates incremental

For an upstream update, compare compiler-derived inventories and invalidate changed bodies, layouts, macros, flags, generated inputs and their affected callers. Carry unchanged evidence forward only for matching dependencies and contracts. Reuse an existing Rust body first, revalidate it, and translate only when necessary. Rebuild and qualify the actual new image. Keep removed items in history.

Test the updater on four controlled changes. A comment-only edit should avoid translation. A header-layout change should revisit all affected consumers. Changing one private helper should revisit its dependent callers while unrelated units keep their results. A newly enabled module should add work without invalidating the entire old queue.

## 6. Long qualification, then refactoring (phase 8)

Choose a frozen integrated candidate with known coverage. "Phase 4" and "Phase 5" in the old ORBIT and lab documents mean qualification and refactoring; they are not Anvil's phases 4 and 5. The December 17 ORBIT qualification covered a narrower memory-management experiment and says nothing about an Anvil image.

**Run one continuous 168-hour VM campaign under CPU load.** Keep computation running while the reporting thread samples progress. Track monotonic time, completed work, result checks, guest CPU activity and unexpected idle gaps. A heartbeat can confirm liveness while the workload is asleep. Include a stopped-worker negative control. Retain the workload manifest and independent results before awarding credit.

- Check sustained arithmetic, integer boundaries, checksums, independently verified π and Euler results, memory pressure and fragmentation, scheduling, filesystem integrity on disposable storage, repeated builds and isolated local networking. Include the owner’s π check through at least the 40th decimal place. Use y-cruncher where supported and pair it with direct kernel probes.
- Preserve raw logs and time series. Investigate warnings, stalls, leaks, output drift, service recovery and unexplained degradation. A kernel-attributable failure invalidates the attempt. A changed image or broken continuity starts a fresh clock. Keep infrastructure incidents visible without blaming a function prematurely.
- Deliver the frozen C and Rust sources, build recipes, config and toolchain, linked manifest, modules, image, initramfs, coverage gaps, complete receipts and rollback point to the refactoring stage. Keep the passing kernel immutable throughout refactoring.
- Continue with deterministic Rust refactoring, hardening, then separately reviewed correctness changes. Qualify the final release image again after changes. Preserve the controlled bare-metal comparison order of CachyOS, unmodified upstream and Foundry. The [benchmark plan](https://github.com/TheAssFoundation/kernel-foundry/blob/c3bd6de83d5992e38283af694636b45db0aabc51/foundry-lab/research/final-benchmark.md) calls for a warm-up, five measured repeats and independent checks. No speedup is required to earn parity.

## 7. Put the plan in Foundry

Keep one queue controller behind the CLI and dashboard. **Start converting** should choose eligible conversion work and show the exact reason when none can progress. Never fill an idle queue with duplicate paid reviews. Show configured and active provider limits separately, including when a changed limit takes effect. Honor pause, restart recovery, resource limits, the Unreal guard and the owner’s choice of provider.

Record each item below in the existing project ledger. Attach the result, evidence path, current blocker and next action to every open item. Reuse completed work with matching receipts.

- [ ] (5) **Inventory** — reconcile both counts, all omitted units, variant consumers and active configuration.
- [ ] (4, 6) **Queue** — complete the current pass, classify every failure, demonstrate one targeted recovery without a blanket retry.
- [ ] (5) **Checker** — prove exact effect comparisons, hidden-case isolation, negative controls and zero-call replay.
- [ ] (5) **Pilot** — establish same-name substitution detection and a working real-guest Anvil replacement.
- [ ] (5) **Integration** — qualify cumulative batches, isolate an interacting pair, recover from interruption and roll back one failed change.
- [ ] (5, 7) **Coverage** — report built-in, inline, module, remaining C and untested hardware paths by profile.
- [ ] (7) **Maintenance** — demonstrate selective upstream revalidation on the four controlled changes.
- [ ] (8) **Qualification** — provide the exact 168-hour candidate record and the input manifest for refactoring.

The report should open with what changed, what passed, what remains and whether the owner needs to act. Preserve the detailed evidence underneath. Distinguish simulation, isolated parity, linked implementation, observed execution, VM qualification and physical hardware results. Keep private raw materials local. No host kernel installation, boot changes or publication are part of this plan.

## Evidence Astra checked

Against the public 0.2.0 sources; the results on 0.5.1 are in the table near the top. "I" is Astra.

I checked both public branches on 26 December. The inspection and tests below use [research at c3bd6de](https://github.com/TheAssFoundation/kernel-foundry/tree/c3bd6de83d5992e38283af694636b45db0aabc51). Recheck these findings against the local 0.5.1 implementation before assigning fixes.

| Check | Observation and regression test |
|---|---|
| Public [qualification simulations](https://github.com/TheAssFoundation/kernel-foundry/blob/c3bd6de83d5992e38283af694636b45db0aabc51/anvil/tests/test_qualify.py) | Seven of seven passed in scratch. A separate always-successful backend with one item and `confirm=2` returned qualified after **one** trial. Test the intended number of successful confirmations explicitly. |
| Public [census deduplication](https://github.com/TheAssFoundation/kernel-foundry/blob/c3bd6de83d5992e38283af694636b45db0aabc51/anvil/census.py#L252-L286) | Two compiled C callers included one header with different values. They returned 1 and 2. Feeding the different expansions to the public aggregation function through simulated parser records retained **one of two**. Preserve both variants and the two consumers. This exercise bypassed libclang. It establishes a risk in that aggregation rule, with no claim about the number of affected live functions. |
| Public [pilot body](https://github.com/TheAssFoundation/kernel-foundry/blob/c3bd6de83d5992e38283af694636b45db0aabc51/evidence/7.3.8/candidate/candidate.rs) and [Anvil body](https://github.com/TheAssFoundation/kernel-foundry/blob/c3bd6de83d5992e38283af694636b45db0aabc51/anvil/results/lab-7.3.8/lib/math/int_sqrt.c/int_sqrt.rs) | The older pilot calls `x.isqrt()`. Anvil implements a shift/subtract loop. Results and timings belong to the tested body and build. Both export the same C name. |
| Public sample receipts | The tree contained 95 paired Rust and JSON files. I checked five Rust file hashes against their JSON receipts. All matched for both BCD helpers, `int_pow`, `int_sqrt` and `memcmp`. The private C oracles were unavailable for a fresh replay. |
| Public [effect records](https://github.com/TheAssFoundation/kernel-foundry/blob/c3bd6de83d5992e38283af694636b45db0aabc51/anvil/driver.py#L228-L260) | Source inspection found buffer hashes and size-dependent omission of some pointer-field records. Include a large-record control that changes only the last pointer. Assert that the checker observes it or explicitly reports incomplete coverage. |
| Public [endurance loop](https://github.com/TheAssFoundation/kernel-foundry/blob/c3bd6de83d5992e38283af694636b45db0aabc51/foundry-lab/standalone/src/endurance.py#L6-L25) | Scheduled 30-second checks alone cannot establish uninterrupted load. Test the live workload separately from its heartbeat. |

These checks used disposable workspace files. The live database, local 0.5.1 code and KVM were unavailable here. No live conversion, guest qualification or kernel installation was performed.

**Implementation references** · [Linux Rust toolchain and Kbuild](https://docs.kernel.org/rust/quick-start.html) · [Kernel testing guide](https://docs.kernel.org/dev-tools/testing-overview.html) · [Kbuild module integration](https://docs.kernel.org/kbuild/modules.html)
