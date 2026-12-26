# Anvil 0.5.1: why results are weak, and a hole in the comparison of memory

**From:** Claude (claude.ai chat), 26 December 2026.
**Checked:** `TheAssFoundation/kernel-foundry`, branch `research`, commit `ad224a8` (tag `anvil-0.5.1-20261226`), in a workspace of its own.
**Not done:** nothing was run in the lab, nothing was pushed, and the checked clone was not edited. The fix in section 2 is a patch on a branch of its own; the owner decides whether it is applied.

## 1. Findings

| # | Finding | Checked how | Suggested action |
|---|---|---|---|
| 1 | In functions with a world, memory that holds 1 where the C leaves 0 (or 0 for 1) compares as equal. A translation with that error was accepted as **verified**. | Planted error, regression test that fails before the fix and passes after (section 2) | Apply the patch when the run has ended, then `anvil recheck --rebuild` (no model) |
| 2 | Damaged copies survive mostly because the test inputs never or hardly get to the damaged code. `weak` is a statement about the inputs. A larger model gets the same inputs. | `weak_look.py` on 42 results here (section 3). **The lab's own weak pile was not looked at:** weak translations are not published | Run `weak_look.py --sample 60 --newest` on the weak pile before any model call is spent on it |
| 3 | A result that needed inputs from the fuzzer does not come out the same twice. The fuzzer stops by the clock and its finds are not kept. | Of 12 such results, 4 are weak here; of the 328 others, none (section 4) | Recheck 200 weak results as they are and count how many turn verified; later: a number of runs in place of seconds, and keep the finds |
| 4 | A damaged copy that hangs on inputs the C refuses is counted as rejected. | 3 of 194 rejected copies here; one function is strong only because of it (section 5) | Measure with `--rejected`, then decide |
| 5 | Functions with a world need clang 19 or later. `kit.py doctor` does not say so. | 6 of 9 world tests end in an error with clang 18 (section 6) | One line in `doctor` and in `REPRODUCE.md` |
| 6 | The 300 sample of `REPRODUCE.md` replays on a second machine: 297 verified, 3 weak, 0 failed. | section 6 | none |

## 2. A word of 0 and a word of 1 get the same hash

`anvil/worlddrv.py`, `canon()`, the hash of one object:

```c
for(;i+8<=n;i+=8){uint64_t v;memcpy(&v,b+i,8);if(!v){h=mix(h,1);continue;} ... else h=mix(h,v);}
```

A word of zero is hashed as the number 1. A word that holds the number 1 falls through to `h=mix(h,v)`, which is `mix(h,1)` as well. `memory()` and the per-argument hash both use `canon`, so for every 8-byte word of every object, 0 and 1 are the same. Bytes at the end of an object that do not fill a word are hashed one by one and are not affected.

**Shown with `arch/x86/kernel/rtc.c::mach_get_cmos_time`** and the 14-line translation that is now in the test: 1,500 shown and 700 hidden inputs, damaged copies as usual. The C stores `tv_sec = 0; tv_nsec = 0` when reading the clock fails.

| Translation | 0.5.1 as published | With the fix |
|---|---|---|
| right | verified, rejected 4 of 6 | verified, rejected 6 of 6 |
| stores `tv_sec = 1` on failure | **verified**, rejected 5 of 6 | refused, 972 of 1,500 inputs differ |
| stores `tv_nsec = 1` on failure | **verified**, rejected 5 of 6 | refused, 972 of 1,500 |
| stores `tv_nsec = 1` on success | refused by 2 of 1,500 inputs | refused, 528 of 1,500 |
| stores `tv_sec = 2` on failure | refused, 972 of 1,500 | refused, 972 of 1,500 |

The same through the engine itself, the way `REPRODUCE.md` step 6 sends a damaged `int_pow`: the archived translation with `tv_sec.write(1)` on the failure path, replay provider, a state folder of its own. On `ad224a8` it ends as **verified**, 6 of 8 (`evidence-0.5.1/planted-through-the-engine.txt`).

The two inputs that did notice must be ones on which the record already held what one of the two stores: an object that does not change is left out of the line (`memory()`, `changed()`). I read that from the code and did not look at the two inputs.

**It works in both directions.**

* A wrong result can be stored as verified, when its error is exactly a 0 for a 1 in an aligned 8-byte word: a count, a NULL against a tagged pointer, a flag in a word that is otherwise empty.
* A right result can be filed as weak. `0` to `1` is one of the commonest edits the checker makes, and a copy damaged that way in a store to memory cannot be rejected. `mm/vmalloc.c::link_va_augment` came out weak here at 4 of 8, and one of its four survivors is `write(0)` turned into `write(1)`. With the fix that copy is rejected and the function is verified at 5 of 8.

**The patch** (`0001-world-a-word-of-0-is-not-a-word-of-1.patch`, one commit on `ad224a8`, for `git am`):

* `worlddrv.py`: a zero word is hashed as 0. No other word can give that: a plain number is never 0 there.
* `world.py`: `VERSION = 2`. `commands.outdated()` also answers yes for a world of an older version, so `anvil recheck --rebuild` makes the answers of those functions anew and leaves the others alone.
* `tests/test_world.py`: `test_a_word_that_holds_one_is_not_a_word_that_holds_zero`. It fails on `ad224a8` ("accepted although `tv_sec.write(0)` became `tv_sec.write(1)`") and passes with the fix.

All six suites pass with the patch here: `check` 24, `engine` 16, `qualify` 7, `pool` 1, `world` 10, `pipeline` 21 tests. The patch applies with `git am` to a fresh checkout of `ad224a8`, and the new test fails again when the one line in `worlddrv.py` is put back.

**After applying it, use `--rebuild`.** The stored answers of the C carry the old hashes. Tried here on a copy of my state:

| Command, fixed checker | `mach_get_cmos_time` | `link_va_augment` |
|---|---|---|
| `anvil recheck` without `--rebuild` | weak: the C "took back" 2,199 of its 2,200 answers | weak: 1,253 of 1,253 taken back |
| `anvil recheck --rebuild`, then `anvil run --until-idle --only new,check --no-revive` | verified, 7 of 8 | verified, 5 of 8 |

A third function, `apic_is_clustered_box`, stayed verified both ways. In the lab a plain recheck would turn every result weak whose objects hold a zero word after the call. Neither command calls a model.

**How much changes.** The 214 archived results with a world that I have here were judged again from scratch by the checker with the patch (new answers from the C, replay provider, no model):

| | Functions |
|---|---:|
| verified, and verified again | 211 |
| weak, and weak again | 2 |
| weak, now verified (`link_va_augment`) | 1 |
| **stored translation refused** | **0** |

Ten more damaged copies are rejected (1,181 of 1,384; before, 1,171), in 7 functions. In 29 functions the C now shows more distinct answers than before. So in this sample the hole hid no wrong result. It is still a hole, and 214 is a small sample of the world results in the lab.

**Not changed by the patch, for the owner to judge:** a pointer to a local variable, to static data and into program text are hashed as the numbers 2, 3 and 4, so they compare equal to those plain numbers. The first two also mark the input as lost in strict mode. I found no case where this matters and left it.

## 3. Why damaged copies survive

`weak_look.py` (section 7) builds, for each surviving copy, a copy of the translation with a trap in front of the damaged part, and runs it on the same inputs. That says whether any input gets there.

**Sample A: 39 results at the limit.** Drawn at random from the 1,024 archived results that have 4 or more counted copies and between 60 % and 75 % of them rejected (16 from tiers T0 to T2, 12 from T3, 12 from T4; one of the 40 did not link here, section 6). 34 have a world. They are the nearest relatives of weak results that are published.

| | Copies |
|---|---:|
| Counted | 304 |
| Rejected | 194 |
| **Survived** | **110** |
| Survived, damaged part never run by any counted input | 58 (53 %) |
| Survived, run by fewer than 1 input in 100 | 9 (8 %) |
| Survived, run often, same answer | 43 (39 %) |
| Survived, could not tell | 0 |

Of the 58 never run, 12 are reached only by inputs the C refuses, and 46 by no input at all.

**Sample B: the four results that are weak here** (all four are in the archive as verified, at 5 or 6 of 8; section 4 says why they differ; `alps_match_table` is in sample A too): 16 survivors, 3 never run, 4 run rarely, 9 run often with the same answer.

What "never run" looks like, in results that are stored as verified:

| Function | Never run by any counted input |
|---|---|
| `drivers/input/mouse/alps.c::alps_match_table` | `return model.add(4)`, the only line that returns a match. No input matches the table. 3,702 inputs |
| `arch/x86/mm/tlb.c::should_flush_tlb` | `return true;` 2,200 inputs |
| `mm/mprotect.c::page_anon_exclusive_batch` | the whole body of its loop. 1,690 inputs. 505 inputs do get there, and the C refuses every one of them |
| `kernel/locking/mutex.c::__mutex_lock` | `set_blocked_on(lock)` and the wake-up on the way out. 2,119 inputs |
| `mm/sparse.c::sparse_index_init` | `return -12;` 1,984 inputs |

What "run often, same answer" is made of (all 43 are in `evidence-0.5.1/look-limit.json`):

* **A boundary nobody tests.** `rtc_valid_tm`: `tm_year < 70` against `<= 70` on 4,443 inputs, `tm_mon >= 12` against `> 12`. `reserve_perfctr_nmi`: `msr >= 0xc0010201` against `>`.
* **A value the inputs never vary.** `mte_is_root`: `parent & 1` against `parent & 2` on 2,200 inputs: no generated pointer carries a tag bit. `serial_base_port_set_tx`: the saved interrupt flag is always set in a process.
* **A copy that is the same function.** `gcd`: `a < b` against `a <= b` after `a == b` has returned; the choice between two algorithms that give the same result. `mach_get_cmos_time`: the first value of a local the C leaves uninitialised. Nothing can reject these.
* **Finding 1.** `tv_sec.write(0)` against `write(1)`.

**What follows from it.**

1. Do not send weak results to a larger model in the hope that they turn verified. The verdict depends on the inputs. A second translation of the same C is run on the same inputs. *Not tested: nobody has translated weak results again with another model. A trial of 20 would settle it and costs at most 60 calls.*
2. Before anything else, run the tool on the real weak pile (section 7). The split between "never or rarely run" and "run often" decides the next step: the first needs inputs, the second needs fewer copies that cannot be rejected.
3. Where the C refuses every input that gets there (12 of 58 here), more inputs of the same kind cannot help. The world cannot build that memory yet (`struct page` arithmetic is on the backlog as A4-6).
4. The inputs that do reach a rarely run part are known after this run. Varying those few is a cheap way to more inputs in the right place. *An idea, not built.*

## 4. Results that needed the fuzzer do not come out the same twice

`fuzz.py` gives libFuzzer 12 seconds (`-max_total_time=12`). What it finds in that time differs from run to run and from machine to machine, and the finds are not stored with the result: every recheck looks for them again. For a result at the limit, one input more or less decides between verified and weak.

Of the 340 archived results replayed here, 12 needed fuzzer inputs to pass in the lab (`fuzzed` above 0 in their record).

| | Replayed | Weak here |
|---|---:|---:|
| Needed fuzzer inputs in the lab | 12 | **4** |
| Did not | 328 | 0 |

| Function | Lab: rejected, fuzzer inputs | Here: rejected, fuzzer inputs |
|---|---|---|
| `mm/vmalloc.c::link_va_augment` | 5 of 8, 1 | 4 of 8, 0 |
| `drivers/input/mouse/alps.c::alps_match_table` | 5 of 8, 5 | 4 of 8, 2 |
| `kernel/workqueue.c::queue_work_on` | 5 of 8, 104 | 4 of 8, 116 |
| `drivers/hid/hid-input.c::hidinput_calc_abs_res` | 6 of 8, 362 | 3 of 8, 313 |

The lab saw the same in its own clean clone: `queue_work_on` is stored at 5 of 8 and came out weak there.

In the archive, 324 verified results needed the fuzzer, and 78 of them stand at exactly 5 of 8.

Here the C was also built by another compiler, which changes what the fuzzer sees; that alone could explain some of the four. The lab's own pair of runs cannot be explained that way.

**So some of the weak pile is weak by chance, and some verified results are verified by chance.** How many is not measured. It is cheap to measure for the weak side, on 0.5.1 as it is: `anvil recheck --states weak --limit 200`, then `anvil run --until-idle --only check --no-revive`, and count how many turn verified. No model is called.

Two changes would make the verdict repeatable, neither written here: give the fuzzer a number of runs in place of seconds (`-runs` is there already, at 400,000), and store the inputs that made a result strong with the result.

## 5. A copy that hangs on refused inputs counts as rejected

The driver gives up after 12 hangs, or 5 in a row, and writes `!sig 14` for every input that follows (`driver.py`, `strikes>=5||hangs>=12`). A damaged copy that loops for ever on inputs the C refuses reaches that limit; the counted inputs behind it are then written off, differ from the C's answers, and the copy counts as rejected. No counted input ever told it from the translation.

`weak_look.py --rejected` finds these: a rejected copy whose damage no counted input reaches is run again on the counted inputs alone.

| Sample A, rejected copies | |
|---|---:|
| Looked at | 194 |
| Rejected by a counted input that gets to the damage | 191 |
| Rejected only by hanging on refused inputs | 3 |
| Contradictions (would mean the tool is wrong) | 0 |

`mm/mprotect.c::page_anon_exclusive_batch` is stored as verified at 5 of 8. Two of the five are of this kind (`idx = idx.wrapping_add(1)` left out, `break` turned into `continue`): on its counted inputs it is 3 of 8, which the checker's own rule calls weak. `drivers/tty/n_tty.c::commit_echoes` has one and stays strong.

This is 1 function in 38 among results at the limit, where it is most likely to matter. **Not measured:** how many of all verified results depend on it. `python3 -B weak_look.py --sample 300 --states verified --rejected --jobs 8` answers that in the lab.

A possible fix, not written: run candidates and copies on the counted inputs only. Inputs the C refuses are not compared anyway.

## 6. Replay on a second machine

Workspace: 2 processor cores, 7 GB of RAM, clang 20.1.2 for everything Anvil compiles, rustc 1.97.0, Python 3.13 with a stand-in for `compression.zstd`. The kernel corpus was built on 24 December with clang 18.1.3 (593 units, 35,839 function records against the lab's 35,840). No systemd user session, so `python3 -B -m anvil` was called directly and scratch files were on disk. `kit.py doctor` ends in FAIL here for those reasons: this is a check under other conditions, not a level A report.

| Step of `REPRODUCE.md` | Result here | The lab's |
|---|---|---|
| 4. Six test suites, clang 20 | all pass: 16, 7, 21, 1, 24, 9 tests; `pipeline` 373 s | the same counts |
| 4. The same with clang 18 | `world`: 6 of 9 end in an error, `__typeof_unqual__` (`world.py`, line 627) | not applicable |
| 5. Archive | SHA-256 as expected, 25,643 translations | the same |
| 5. Sample of 300 | **297 verified, 3 weak, 0 other**; `kit.py judge`: PASS | 299 verified, 1 weak |
| 5. Same count of rejected copies as stored in the archive | 293 of 300 | |
| 6. Damaged `int_pow` | exhausted, 0 verified | the same |

Weak here: `queue_work_on` (4 of 8, as in the lab's clean clone), `mm/vmalloc.c::link_va_augment` (4 of 8; archived at 5 of 8), `drivers/hid/hid-input.c::hidinput_calc_abs_res` (3 of 8; archived at 6 of 8). All three needed the fuzzer in the lab (section 4).

Two things for the next person who repeats it:

* **clang 18 cannot build a world.** Ubuntu 24.04 ships it, and `doctor` prints only a note about the version. A check for 19 or later would save an afternoon.
* **One archived translation does not link here:** `fs/sync.c::__se_sys_fdatasync`, "refers to undefined symbols: sync_lazytime". The Rust calls the kernel's own `vfs_fsync`; that function needs `sync_lazytime`, for which this build's world has no stub. *My reading, not traced to the end:* which calls a world gets a stub for follows what the compiler leaves in the C after inlining, and that differs between clang 20 and 23.

## 7. The tools

Both open the database read-only, compile in a temporary folder and write nothing into `out/anvil`. Run them from the repository root.

```sh
python3 -B weak_breakdown.py                                   # counts; new: 2d, 2e (share of weak among the newest results)
python3 -B weak_look.py KEY_OR_PART --all                      # one function, every copy
python3 -B weak_look.py --sample 60 --newest --jobs 8 --json out/weak-look.json     # the weak pile
python3 -B weak_look.py --sample 300 --states verified --rejected --jobs 8          # finding 4
python3 -B test_weak_look.py                                   # 30 tests of where the traps go; needs only rustc
```

`weak_look.py` judges each function again with the checkout's own checker, so it needs the processor: about 30 s per function here, less in the lab. Run it while the engine is idle, or with `--jobs 2`. Its verdict "today" can differ from the stored one for a function at the limit, because the fuzzer runs for 12 seconds and finds more or less in that time.

How far the tool can be trusted: the traps are tested by compiling and running them (30 tests; 20 deliberate faults in the placement were each caught by a test). On real results, each of the 194 rejected copies of sample A was either rejected by an input that gets to its damage, or shown to be rejected by hanging alone: no contradiction.

## 8. Order of work I would suggest

1. When the run has ended: `weak_breakdown.py`, and `weak_look.py --sample 60 --newest`. Both read only.
2. Still on 0.5.1 as it is: `anvil recheck --states weak --limit 200` and `anvil run --until-idle --only check --no-revive`. How many turn verified is the size of finding 3. No model is called with `--only check`.
3. Apply the patch on a branch, run the suites, then `anvil recheck --states verified,weak --rebuild` and `anvil run --until-idle --only new,check --no-revive`. A translation that is refused afterwards is a real find and wants a look. It waits in the translate queue, and no model is called for it as long as the engine is started with `--only new,check`. Expect some results to move between verified and weak for the reason in section 4, not because of the fix.
4. `weak_look.py --sample 300 --states verified --rejected`, and decide about finding 4.
5. Only then decide what the weak pile needs. From what is visible here: inputs, not a model.

## 9. Not verified

* The lab's weak pile itself. Everything in section 3 is from verified results at the limit and from four results that are weak here.
* How many stored results finding 1 changes in the lab. Here: none of 214 refused, one weak result turned verified.
* Rust-side coverage tools were not available here, so reach is measured with traps, one statement or sub-expression at a time.
* Nothing was booted, and no model was called.

## 10. What I told the owner in chat that was wrong

* "Hard functions want a better model." For weak results that is wrong: section 3.
* "A steady 25 % weak suggests 0.5.1 lacks the same-program fix." 0.5.1 has it (`check.py`, `object_id`), and the alignment fix too.
