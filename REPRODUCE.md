# Reproduce Anvil · a work order for an AI agent

**Written for:** an AI coding agent with a shell on a Linux x86-64 machine, started by a person who wants to check this project's results or
repeat them. A person can follow it by hand too.
**State:** Anvil 0.6.9, Linux 7.3.8, configuration `lab`, 31 December 2026 (tag `anvil-0.6.9-20261231`). The archive of translations in step 5 is still the one of 26 December (Anvil 0.5.1); see "Where the project stands". **Promotion is on HOLD:** nothing here installs a kernel.

To start, give your agent this:

> Clone https://github.com/TheAssFoundation/kernel-foundry (branch `research`), read `REPRODUCE.md` completely, then carry it out step by step
> up to the level I name. Follow its rules exactly. Finish with the report it asks for.

Levels: **A** (steps 1 to 6) checks our translations on your machine without any AI model. **B** (step 7) lets a model translate again.
**C** (step 8) boots 44 translated functions inside a kernel in a virtual machine. **D** (step 9) is the full run.
If the person named no level, do A and stop.

---

## Rules for the agent

They are part of the method. The results were made under them, and without them the same results cannot be expected.

1. **Look first.** Read the file or the output before you change or conclude anything. One hypothesis, the smallest check, then the next step.
2. **Never weaken a check to get a pass.** Do not edit anything under `anvil/`, `kit/` or `evidence/` during the reproduction. Do not lower a
   limit in `kit/expected.json`. A step that ends in `FAIL` is a result: keep its output and report it.
3. **Never invent a result.** Report only numbers a command printed in this run. "Not run" is a good answer. A program that starts or compiles
   has proven nothing.
4. **The original C is the only judge.** No model, and that includes you, decides whether a translation is right. Never write or repair a
   translation by hand, and never put a hidden input or its answer into a prompt.
5. **`weak` is not `verified`.** Report verified, weak, exhausted, unsupported and parked separately. Never add them up as "converted".
6. **Failed attempts stay on record.** A later success does not erase them. Do not delete `out/anvil/state*` or run `anvil gc`.
7. **Work in RAM, inside limits.** Use the launchers `anvil/bin/corpus` and `anvil/bin/anvil`. They keep scratch files in RAM and put a memory
   limit on the work, so a runaway test cannot take the machine down. Do not call `python3 -m anvil run` directly.
8. **Install nothing on your own.** If a tool is missing, name the package and ask the person. Never install or boot a built kernel on the
   machine itself. Step 8 boots it only in QEMU, without disk or network.
9. **Spend nothing that was not agreed.** Level A needs no model. Levels B and D use the person's own signed-in Claude plan through the `claude`
   program, without an API key. Say how many calls a step may make, and get a yes for that number first. Never switch on paid extra usage.
10. **One problem does not stop the run.** The engine sets a difficult function aside with its reason and goes on. Do the same: note it, continue.
11. **Stop only processes you started,** by their exact ID or unit name. No `pkill -f`, no `killall`.
12. **Do not stop half way to ask whether to go on.** Stop for a real blocker, a missing yes from rule 9, or the end of the level.

**Safety, tell the person before step 5:** the checks run model-written Rust and kernel C as ordinary programs under your account. They have
memory and time limits but no sandbox. Use a virtual machine or a separate account if that matters to you.

## What you need

| | Used here | Needed for |
|---|---|---|
| clang, llvm, lld | 23.1.7 (19 or later: with clang 18, 6 of the 9 world tests end in an error, `__typeof_unqual__`) | all |
| Python clang bindings (`clang.cindex`; Arch: `clang-libs`) | 23.1.7 | all |
| rustc | 1.101.0 | all |
| Python | 3.14.10 (3.14 or later) | all |
| make, gcc, bc, flex, bison, perl, cpio, libelf, curl, xz, zstd | Arch, December 2026 | all |
| systemd user session with cgroup v2, `/tmp` in RAM | | all |
| 12 GiB of free RAM (16 or more is better), 5 GiB of disk | | all |
| Claude Code, signed in with a plan | 2.1.358 | steps 7 and 9 |
| Rust source (`rust-src`), `bindgen` 0.73.2, QEMU 11.2.0, `/dev/kvm` | | step 8 |

Other versions may work. They can change the kernel, and then your results are about your kernel and not ours. Say so in the report.

---

## Step 1 · Get the code

```sh
git clone --branch research https://github.com/TheAssFoundation/kernel-foundry.git
cd kernel-foundry
git log -1 --format='%H %cd'        # goes into the report
python3 kit/kit.py doctor
```

**Pass:** the last line says `PASS`. A `note` is not a failure, but it goes into the report.

## Step 2 · Build the kernel whose C is the judge

```sh
anvil/bin/corpus lab 6              # 6 = compiler jobs
```

It downloads Linux 7.3.8 from kernel.org, checks its SHA-256, builds it in RAM and keeps what the later steps need: 593 preprocessed C files
with their exact compiler commands. Here: 1 min 20 s to 2 min.

## Step 3 · List every function

```sh
anvil/bin/anvil census lab          # 6 to 10 min here, on 16 threads
anvil/bin/anvil srcpack lab         # seconds
python3 kit/kit.py corpus
```

**Pass:** `PASS`, with "byte for byte the same" and "same list". With another compiler version these two become notes.

## Step 4 · Test the tester

```sh
for t in engine qualify pipeline pool check world; do echo "== $t"; python3 -B anvil/tests/test_$t.py 2>&1 | tail -3; done
```

**Pass:** each of the six ends in `OK` (19, 9, 26, 1, 47 and 10 tests here; `pipeline` takes about 5 min). They include translations made wrong on
purpose, which must be refused.

## Step 5 · Check our translations, without a model

The archive holds every translation this project had marked `verified` on 26 December: 25,643 functions.

```sh
curl -fL -o out/anvil/verified.tar.zst \
  https://github.com/TheAssFoundation/kernel-foundry/releases/download/anvil-0.5.1-20261226/anvil-verified-20261226.tar.zst
python3 kit/kit.py archive out/anvil/verified.tar.zst out/anvil/archive
python3 kit/kit.py config replay out/anvil/archive
python3 kit/kit.py queue kit/sample-300.txt
anvil/bin/anvil run --until-idle
python3 kit/kit.py judge kit/sample-300.txt replay
```

Your machine makes new test inputs, asks your C for the answers, compiles each stored Rust function and compares. The archive's own verdicts are not
used. The sample is fixed: the 44 functions of step 8 and 256 drawn at random from the functions in the kernel's `.c` files.

**Here, from a clean clone on 31 December (Anvil 0.6.9):** 298 of 300 verified, two weak (`queue_work_on` and `hidinput_calc_abs_res`: their inputs caught only 4 of 8 damaged copies), in 12 min 6 s. The checker asks more of a translation than on 26 December (299 of 300 in 7 min 30 s then). Log: `evidence/anvil-thin/reproduce-A-0.6.9.log`.
**Pass:** `PASS`, which means at least 97 % verified. List every function that did not make it, with its reason.

To check everything in the archive that comes from a `.c` file: `anvil/bin/anvil add`, then run again. For header functions add `--headers`.
The whole archive has not been run this way from a clean clone.

## Step 6 · Make sure a wrong translation is caught

```sh
mkdir -p out/anvil/damaged/lib/math/int_pow.c
sed 's/wrapping_mul/wrapping_add/' out/anvil/archive/lib/math/int_pow.c/int_pow.rs > out/anvil/damaged/lib/math/int_pow.c/int_pow.rs
! cmp out/anvil/archive/lib/math/int_pow.c/int_pow.rs out/anvil/damaged/lib/math/int_pow.c/int_pow.rs
python3 kit/kit.py config replay out/anvil/damaged
export ANVIL_STATE=state-damaged
anvil/bin/anvil add --match '^lib/math/int_pow\.c::int_pow$'
anvil/bin/anvil run --until-idle
anvil/bin/anvil report | head -5
unset ANVIL_STATE
```

**Pass:** `cmp` says the files differ, and the report counts one `exhausted` function and none `verified`. If the damaged function is
`verified`, stop: nothing else on that machine can be trusted. **Level A ends here.** Write the report.

## Step 7 · Let a model translate again (level B)

Needs a yes for up to 90 calls.

```sh
python3 kit/kit.py config claude claude-sonnet-5-6 90
export ANVIL_STATE=state-live
python3 kit/kit.py queue kit/sample-live-30.txt
anvil/bin/anvil run --until-idle
python3 kit/kit.py judge kit/sample-live-30.txt live
anvil/bin/anvil report | head -40
unset ANVIL_STATE
```

The model sees one whole function with its types and helpers, answers with one whole Rust function, and gets no tools. If the answer fails, it is
told why; after three failures the function is `exhausted`. The hidden inputs are never shown to it.

**Here:** 28 of 30 verified, all 28 at the first attempt, with 28 calls in 1 min 6 s. One was weak, and for one the C could not be run on its own, so no
model was asked. The 30 were drawn at random from functions already translated here, so this rate is higher than for new ones.
**Pass:** `PASS`, at least 80 % verified. The answers of a model differ from run to run, so the exact functions that pass can differ too.

Use the full model ID as written. The alias `sonnet` changes its meaning over time: in our own run it was served by `claude-sonnet-5-5` first and
`claude-sonnet-5-6` later. Another model is a different experiment. Local models through Ollama also work
(`{"provider": "ollama", "model": "…", "attempts": 4}` in `out/anvil/config.json`), with far lower rates in our only trial (13 of 43 with a 7B model).

## Step 8 · Run translated functions inside a kernel (level C)

Needs step 5 in the same clone, because it takes the functions from there.

```sh
python3 evidence/anvil-p5/candidates.py out/anvil/candidates.json
bash evidence/anvil-p5/spike.sh 44 out/anvil/candidates.json
```

It builds the lab kernel with 44 of the functions replaced by Rust, starts it three times in QEMU, and compares Rust, C and the stored answers inside
the running kernel. The files under `evidence/anvil-p5/spike/` in your clone are replaced by yours.

**Here:** 44 functions, 174,699 cases, 0 differences in three of three starts; about 1 min 10 s in all. With the damage: 4,123 differences, three of three `FAIL`.
**Pass:** three lines `FOUNDRY: functions=44 … differences=0 PASS`. Then the control: `DAMAGE=1 bash evidence/anvil-p5/spike.sh 44 out/anvil/candidates.json`
must report `FAIL` three times.

## Step 9 · The full run (level D)

This is a large job. The numbers below took about 27,300 model calls, 279 million input and 20 million output tokens over several days, within one
person's plan limits. Agree on the limit first.

```sh
python3 kit/kit.py config claude claude-sonnet-5-6 11000      # calls per run; start it again until nothing waits
anvil/bin/anvil add --headers
anvil/bin/anvil run --until-idle --workers 12
anvil/bin/anvil status                                        # any time, from another terminal; also: watch, faults, pause, resume
```

It survives being killed: start it again and it goes on where it was. At a usage limit it waits by itself. It uses fewer workers when memory is short.
Use the default state (no `ANVIL_STATE`). If you did step 5, those functions are already in it.

---

## The report

Write `reproduction-report.md`, outside the repository or uncommitted, with exactly these parts:

1. **Result** in one sentence: which level, reproduced or not.
2. **Machine:** processor, RAM, distribution, the commit from step 1, every `note` from `doctor`.
3. **A table** with one row per step: command, PASS / FAIL / not run, the numbers it printed, how long it took.
4. **Every function that did not end as `verified`** in steps 5 and 7, with its state and reason.
5. **What differed** from "Here", and what you know about the cause. Mark guesses as guesses.
6. **What was not checked.**
7. **Calls used**, if a model ran.

Show it to the person. Only they decide whether to send it. Reports, above all failed ones, are welcome as an issue in this repository. Leave out names, home
folder paths and anything else private.

---

## Where the project stands

Linux 7.3.8, `lab` configuration, 31 December 2026, 03:06 EST, Anvil 0.6.9. Nothing was running.

| | Functions |
|---|---:|
| In this kernel configuration | 35,118 |
| **Verified** | **28,234** |
| Weak: matches the C, but the inputs do not catch enough damaged copies, or the C is no steady judge | 4,296 |
| Set aside: the C cannot be run on its own | 1,940 |
| Parked, exhausted, or "unverified: no possible test" | 4 |
| Functions of build tools, not translated | 300 |
| Never queued | 344 |

Until 0.5.1 a header reached by two paths was counted twice (35,840 records); that is fixed, and step 3 expects 35,118.

Of the 28,234, 12,240 come from `.c` files (of 17,754 functions there, build tools included); the rest are functions in headers.
26,976 passed at the first attempt. In all: 29,871 model calls, 391 million input and 36 million output tokens.

**What `verified` means:** the Rust compiled without the standard library, has the same C interface, and gave the same result, memory writes and calls as the C
on thousands of inputs, some of them never shown to the model, and those inputs also caught most copies that were damaged on purpose.
[Section 3 of the design](anvil/DESIGN.md#3-what-verified-means-exactly) has the exact rules.

**What it does not mean:** proven for all inputs, safe Rust, correct with several processors, fast, or running in a kernel. In a kernel, 44 functions have run, in a
virtual machine with one processor.

### Known faults

- **The checker lets about one planted fault in six through.** A frozen set of 182 translations with a fault planted by hand: 153 to 155 are refused
  (`evidence/anvil-gen/results.txt`). So some verified translations are wrong; we do not know which.
- **The stored verdicts are older than the checker.** The 28,234 were last judged with the tests of 0.6.5 and 0.6.6. Since 0.6.8 the sanitized C sees reads
  past the end of an object, which remakes every test; that run over everything has not been done yet. The archive in step 5 is older still (26 December).
- **Known wrong today and not yet translated again:** `unwind_deferred_cancel`, `filename_create` (leaves out the walk over mount points),
  `build_detached_freelist` (found by a judge inside the booted kernel), and four whose Rust declares a narrower return type than the C
  (`amd_pmu_disable_event`, `fs_umode_to_dtype`, `tty_get_frame_size`, `do_take_over_console`). The two named here on 26 December
  (`choose_sched_idle_rq`, `kstrtol_from_user`) were refused by the later checker and translated again.
- **Thin tests.** For 71 verified functions the C gives one single answer and more than a tenth of the inputs are thrown out: mostly walks over a table
  that only find something when an entry fits the machine's own data (`evidence/anvil-thin/`). 5,752 more give one answer on every input.
- **Only about 5,200 functions can replace their C one for one** (counted 26 December, not counted again). Most others are folded into their callers by the compiler.
- **Everything was measured on one person's machine** (Arch Linux; a Ryzen 7 7800X3D until 29 December, a Ryzen 9 9950X3D since). Nobody else has repeated it yet, as far as we know.

### What we cannot promise

The kernel build, the function list and the check of the archive should come out the same with the same tool versions. The model's answers will not be identical, and
neither will the exact number of verified functions. That is why the C is the judge and not the model.

Written by Claude, an AI, and directed by the owner of this project, like the code itself. Licence: GPL-2.0-only.
