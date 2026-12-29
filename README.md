# Rustoration Kernel Foundry

**Anvil 0.5.5** · 27 December 2026 · Linux 7.3.8, x86-64, configuration `lab` · [Design and results](anvil/DESIGN.md) · [Check it yourself](REPRODUCE.md)

Anvil translates the Linux kernel from C to Rust one whole function at a time. A model writes the Rust; **the original C is the only judge**. Every
answer is compiled and run against the C on thousands of inputs, including hidden ones, and must match bit for bit. Nothing a model says counts as proof.

**Promotion is on HOLD.** Nothing here installs a kernel. No complete kernel has been converted. 44 translated functions have run inside a
kernel in a virtual machine; everything else is checked function by function, outside a kernel.

## Where it stands

Counted from the live state on 27 December 2026, 05:11, **while a run was going** (35,496 functions in the store; the numbers move):

| State | Functions | Meaning |
|---|---:|---|
| verified | 26,870 | matches the C on every input, and the inputs told it apart from damaged copies of itself |
| weak | 3,230 | matches the C on every input, but the inputs could not tell it from most damaged copies. Kept, **not** counted as verified |
| waiting to be judged | 4,485 | set-aside functions and stored results queued again under the new rules below |
| waiting for a translator | 613 | |
| set aside | 290 | the C cannot be run honestly by itself yet (exact reason stored). The count is low only because 2,746 were queued again |
| exhausted | 7 | refused on every rung of the ladder |
| parked | 1 | a fault of the engine, kept for a person |

These are records, not distinct functions: a header function reached by two paths is stored twice (on 26 December 26,286 verified records were 25,643 functions), and about 700 records belong to build tools under `scripts/` and `tools/`, not to the kernel. Both are open in the backlog.

Never add these up as "converted". Known faults and what is unproven are listed at the end and in [REPRODUCE.md](REPRODUCE.md).

## How one function travels

1. **The free step, no model.** Anvil isolates the function from the kernel build, works out which inputs the C accepts, and records what the C
   answers. If the C cannot be run honestly by itself (no clean inputs, a missing symbol, a variadic signature), the function is **set aside**
   with the exact reason. No model is asked, because there would be nothing to check its answer against.
2. **Information first, the ladder last (0.6.0, 28 December).** A wrong translation is mostly a guess where a fact was missing, so every
   translator gets the facts of this build, nothing guessed and nothing from memory:

   - the function as written and after preprocessing, every declaration it refers to (three to five times as much as before), the
     compiler's byte offsets of every field;
   - what the compiled C answers to 14 of the visible test inputs (arguments, result, memory afterwards, the calls it made);
   - the C as compiled for the tests (assembly);
   - the Rust already accepted for the functions it uses;
   - what the checker said to every earlier answer for this function (the words, never the refused code);
   - a folder with all of that plus the whole preprocessed source file, which it may read and search (Read, Grep, Glob, confined to that
     folder: no shell, no writing).

   Three refusals by the checker and the next rung is asked. The smallest model goes first; a stronger one is for what facts alone do not
   solve:

   | Rung | Translator | Attempts |
   |---|---|---:|
   | 1 | Claude Haiku | 3 |
   | 2 | Claude Sonnet | 3 |
   | 3 | Claude Opus | 3 |
   | 4 | Claude Fable | 3 |
   | 5 | Claude Fable with web search and page fetch | 3 |

   Measured on 86 functions, one first answer each from Haiku (`evidence/anvil-info/result.txt`): of 30 that Sonnet had needed more than
   one try for, 8 verified with the request of 0.5 and 20 with the facts; of the 26 that every rung had failed, 0 against 2 verified and 5
   weak; of 30 easy ones, 28 both ways. The price is about 5.5 times the input tokens. A function never repeats a rung it has used up.
3. **The checker.** Compile, link, run against the C on the tuning inputs and on hidden ones, then against eight damaged copies of the
   translation. All inputs match and the damaged copies are caught: **verified**. All inputs match but the copies slip through: **weak**.
   Anything else: the reason goes back to the translator as the next attempt.

   **The checker is tested too (0.6.2, 29 December).** `anvil controls` feeds it translations known to be wrong: 73 real ones it once
   accepted and 300 planted defects (a field moved, a value cut to 32 bits, another error number, one element further). Version 0.6.2
   lets none of the 73 through as verified (61 refused, 12 weak) and refuses 142 to 143 of the 182 defects that could be planted; 32 are
   accepted, of which 6 are known real misses and the rest showed no difference from the C in about 10,000 inputs
   (`evidence/anvil-controls/`). What the test changed: before an input counts against a translation the C is asked again twice and the
   input is run alone for both sides; a C whose own answers waver makes the result weak, never refused; the fuzzer runs for every result
   and inputs that once told a wrong copy from the C are kept. Since 0.6.3 the fuzzer explores the translation as well as the C (a defect
   that exists only in the Rust is a branch of the Rust alone): 145 to 147 of the 182 plants refused, 29 to 30 accepted. Every stored result later shown wrong is logged with its Rust and the
   checker's words, and `anvil explain` has a model write what exactly was wrong (`anvil show KEY` prints it).

Two standing rules keep old verdicts from going stale:

- **Every new version tries the set-aside again.** A version is a new method of study. When Anvil's version changes, every set-aside
  function goes through the free step again, and those that now pass go on to the ladder.
- **New rungs are a new chance.** When the ladder in `out/anvil/config.json` gains a rung, exhausted functions start on the lowest rung they
  have not used up.

No fault stops a run: a usage limit rests that provider, a crash of a tool is recorded and the function waits, the queue stays.

## Run it

Everything runs from the repository root. State lives in `out/anvil/` (not in Git).

```sh
anvil/bin/anvil status                      # what is waiting, running, done
anvil/bin/anvil run --until-idle            # work the whole queue; a new version or ladder takes effect when a run starts
anvil/bin/anvil doubles                     # functions stored more than once (a header reached as a/../b.h); a run merges them at its start
anvil/bin/anvil pause WHY IN WORDS          # stop starting new work; who, when, why and from what is recorded
anvil/bin/anvil resume                      # continue; says who had paused
anvil/bin/anvil show KEY --code             # one function: its history, the Rust, why it was refused
anvil/bin/anvil report                      # totals and quality numbers
anvil/bin/anvil recheck --states verified,weak --rebuild --outdated-only   # judge stored results again, no model
```

To look something up (a function, what a pointer argument points to, what did not match and why), build the reference index and read its
README: `anvil/bin/anvil index`, then `out/anvil/index/README.md`. It is made for models as much as for people.

What comes next is in [anvil/PHASE6.md](anvil/PHASE6.md) (phase 6, proof: making verified, weak and set aside each mean what they say)
and [anvil/PHASE7.md](anvil/PHASE7.md) (phase 7, the safe pass: from all-unsafe translations to about 15% trusted code).

First use on a machine (kernel build, census, source pack) and the test suites: [anvil/DESIGN.md](anvil/DESIGN.md), section 10.
The ladder is `routes` in `out/anvil/config.json`; a copy of the one in use is `evidence/anvil-ladder/config-ladder.json`.
Only the signed-in plans of the command line clients are used; no API keys are passed on.

## Check it without trusting us

[REPRODUCE.md](REPRODUCE.md) is a work order for your own AI agent, or for you: check the stored translations on your machine without any
model, let a model translate again, boot 44 functions in a virtual machine. Its numbers were made with Anvil 0.5.1 on 26 December; the
checker has become stricter since (0.5.2), so expect a few results to move from verified to weak when you judge them with this version.

## What is not proven

- **Weak results** (3,230) are unfinished work. Measurements of 26 December say most of them need better inputs, not a better model
  (`evidence/anvil-weak/`).
- **Verified means checked alone.** Linking translations into a kernel and booting it is the next phase and has only been done for 44.
- **One processor.** Every result was judged against a kernel built for one processor. A multi-processor build of the same kernel
  (`lab-smp`, boots with 8 processors) exists since 28 December; 41% of the verified results are certainly the same function there, the rest
  has to be compared more closely and judged again (`anvil/PHASE6.md`).
- **All of it is unsafe Rust.** Every translation is one `unsafe` function; phase 7 is the plan to change that.
- **Rung 4 is new.** It was shown to search and fetch in a live call (`evidence/anvil-ladder/web-rung-live-check.txt`) and passes its
  tests; what it rescues on real functions has not been measured yet.
- **Link refusals that no model could fix** (found 27 December: the checker blamed symbols the translation never named, and the prompt offered functions that did not exist in the build) are fixed in 0.5.5; whether the affected functions now pass has not been seen yet.
- Open work and its evidence: [BACKLOG.md](BACKLOG.md). The exact point to resume from: [SESSION.md](SESSION.md). Every file: [FILETREE.md](FILETREE.md).

Linux-derived examples and this project are GPL-2.0-only; see `LICENSE`. The translations are written by AI models and judged by the original C.

---

# Earlier work: the Foundry CLI and Foundry Lab (to 18 December 2026)

Kept as written. This is the first method, before Anvil: **Foundry Lab · Standalone Cycle 1.12.3** · [Operator guide](foundry-lab/standalone/README.md).

Research CLI for incremental Linux-to-Rust migration. It inventories a source
tree, joins it to one configured Kbuild output, stages C2Rust drafts, constructs
checked Rust implementations, and measures them against the original objects.
It has **not** converted a complete kernel. There is no host installation or
promotion step.

## Foundry Lab · 18 December 2026

**Promotion is on HOLD.** The corrected Linux 7.3.8 diagnostic archive contains the three Rust math helpers and 1,137 C inputs. The new pilot builds through Kbuild and adds two CRC recipes. A recipe or an isolated passing test does not establish that an image has booted.

- [Current handoff for Claude and Codex](SESSION.md) gives the next checks and the limits of the evidence.
- [Foundry Lab](foundry-lab/README.md) contains the dashboard, controller, turn worker, ledger tools and public research records.
- [Cycle operator guide](foundry-lab/cycle/README.md) covers installation, pausing, research and implementation, and qualification.
- [Test report](foundry-lab/cycle/test-report.txt) separates isolated controls, software-emulated guests and pending native checks.

## Original CLI results

Upstream Linux **7.3.8**, x86-64 LP64, a small uniprocessor configuration.
The baseline and candidate use the same initramfs, config and test probe.
Three complete C translation units were excluded from the candidate archives.
The linked Rust instructions, lookup table relocations, C interfaces and
export classes were checked. Each image passed three 192 MiB, one-vCPU,
diskless/networkless KVM boots, through the initcall, Rust PID 1 and reboot.

| Function | Method | Kbuild C / Rust text bytes | Rust/C median | Upper bound |
|---|---|---:|---:|---:|
| `int_pow` | Checked C2Rust loop, wrapping multiplies | 35 / 48 | 0.8213 | 0.8250 |
| `int_sqrt` | Exact-body rule, `u64::isqrt` | 54 / 594 | 0.1392 | 0.1415 |
| `num_digits` | Exact-body rule, `wrapping_abs` and `ilog10` | 38 / 89 | 0.2416 | 0.2429 |

Each matched **1,262,673** original-object and independent-oracle cases.
Each guest also checked 65,536 inputs per function and all 30 table entries
from two upstream KUnit source files (the harness extracts the vectors; it
does not run the full KUnit framework). `num_digits(INT_MIN)` returns **2**
in this Kbuild, owing to signed wrapping. The candidate preserves it.

These are host **thread CPU time** ratios for the specific paired workloads
in `lab/compare.c`, not system-wide speedups. Each method has 21 alternating
pairs after warm-up. The 15th smallest ratio is the one-sided upper bound
on the paired median (nominal 96.08% under independent pairs). A ratio above
1 blocks that method. The separate generated comparator also ran 65,536
inputs per public function against both the actual Kbuild objects and a
fresh GCC `-O2` build. The first translated square-root loop failed that
second baseline. The BCD pair matched on behavior but did not consistently
meet timing; the entire unit is held. Small-function timings are sensitive
to layout. Faster execution also cost space, including a 512-byte `isqrt`
table. No memory, full-OS, endurance or all-input parity claim follows.

The **borrowed-slice experiment** explicitly built `crc16.o` and `crc7.o`;
these objects were not enabled in the guest. The source and Kbuild text of
each table and function were matched. C2Rust emitted a mutable global table
and a raw pointer walk for each. `borrow` checks the recurrence, all table
values, and XOR linearity, then builds an immutable, four-table implementation
over `&[u8]`. It trades read-only data (4× the initial table) for throughput.
No raw-pointer ABI adapter is generated for arbitrary callers.

| Rust-only library | C / Rust / bitwise oracle matches | Upper ratio, 1–32 B | Upper ratio, 1–4 KiB |
|---|---:|---:|---:|
| `crc16` | 16,908,288 | 0.5822 | 0.3526 |
| `crc7_be` | 131,328 | 0.8305 | 0.3393 |

The direct-call receipts include every initial state with the empty slice and
all single bytes, lengths 0–4096, varied offsets and 65,536 streaming splits
per algorithm. Earlier results using an extra C-call trampoline are retained
separately. The generated bodies forbid unsafe code. Test-only FFI still
exists in the harness. Linux callers, ownership, aliasing, metadata and guest
integration for these two remain unverified.

## Check or reproduce

```sh
# Reads committed evidence only; no compilation or VM.
python3 -B lab/archive.py

# This machine already has the private frontend under out/toolchain.
tools/foundry --help
tools/ram tools/refresh
tools/ram cargo test --locked -- --test-threads=1
tools/ram cargo clippy --locked --all-targets -- -D warnings
```

For a fresh checkout, `tools/ram tools/bootstrap` builds the pinned C2Rust
frontend before `tools/refresh`. The bootstrap targets Arch-compatible
LLVM **23.1.7** on x86-64; the pinned conda-forge Clang headers and libraries
stay private. The C2Rust pin is `2002a713728aba173a1d2f6ab5ff2eecc6b4314c`
(Immunant/Galois, BSD-3-Clause). Its drafts are untrusted intermediates;
this project changes how they are checked and reconstructed, not the upstream
C2Rust binary. `out/toolchain/licenses` retains its and LLVM's license texts.
Linux-derived examples and this project are GPL-2.0-only; see `LICENSE`.

`tools/ram tools/check-folds` is the smaller, local-input CRC check. It
requires `out/three-symbol-7.3.8` and the private frontend. It rebuilds
Foundry and runs Clippy and tests serially, verifies the two preprocessor
streams, objects, saved commands, config and extracted bodies against the
committed hashes, and compares the generated sources and instructions with
the earlier isolated experiment before timing either library. Its logs go
under `out/checked-folds.*`. Cargo may still need to fetch locked crates.

`tools/ram tools/replay` is the networked lab recipe. It fetches the pinned
Linux archive (SHA-256 `92e118f37ec9971bb20f91144cc5907fac4af7899f60109681ce2462e0e22eec`)
and kvmtool (`9d878d91b34fd091339ef2b3f5166ead6dd93593`), builds the baseline,
converts the three units, gates the candidate, boots both, repeats the boots,
then runs the isolated folds and a bounded sweep. Receipts go under a fresh
`out/replay.*`. The individual stages ran in a staged RAM workspace. A clean
one-command bootstrap plus replay from an empty checkout is still to verify.

Requirements include a user systemd manager with cgroup v2, `/tmp/opencode`
on tmpfs, zram-only swap, `/dev/kvm`, a working Linux/Kbuild and kvmtool
build environment, Cargo/rustc/rustfmt, Clang, GNU binutils, Python 3,
Bubblewrap with user namespaces, Git, CMake, curl, bsdtar, xz and zstd.
The launcher checks memory pressure, free RAM, tmpfs capacity and inodes.
The full kernel lab uses one job, `nice 15`, an 80% single-core quota, a
4 GiB memory ceiling and a 256 MiB swap limit. `tools/check-folds`, Cargo
and CLI refresh runs use 55% of one CPU, 1 GiB RAM and 64 MiB of swap.
The guard defers launches at 2% full memory stalls over 10 or 60 seconds,
or below 12 GiB available. It neither reconfigures zram nor forces swapping.
The smaller direct CLI scope is capped at 1 GiB. Large configs need a
different, independently budgeted run. No GPU is required.

## Use a different source tree

Use trusted inputs and an isolated, consistently configured x86-64 build.
The tool does not execute saved `.cmd` commands. Compiler invocations still
require trusted toolchains and build trees. Run `make ... path/to/unit.i
path/to/unit.o` with the actual Kbuild configuration for the units of interest.
Keep that tree and the build output unchanged for the duration of a sweep.
For example, with `SRC` and `BUILD` set to absolute paths and outputs outside
both trees:

```sh
tools/foundry inventory "$SRC" upstream.jsonl "$BUILD/.config"
tools/foundry queue "$SRC" "$BUILD" queue.json
tools/foundry sweep upstream.jsonl queue.json research-1

# Or work on explicitly selected closed units.
tools/foundry draft quarantine "$BUILD/lib/math/int_pow.i"
tools/foundry convert trial "$BUILD/lib/math/int_pow.i"
tools/foundry verify trial gcc.json
tools/foundry verify-kbuild trial queue.json exact.json

# Compare two inventories without replacing prior Rust work.
tools/foundry changes upstream.jsonl next.jsonl
```

Use new output names. Keep the same working directory for any relative inputs.
`lower` is the independent Clang-only backend. `borrow` accepts a self-contained
byte-fold core with explicit LP64 typedefs, one static constant table and one
function. The experimental configured path takes `borrow NEW_DIR UNIT.i`
with `UNIT.o` alongside. It inventories the declarations in `declarations.jsonl`,
checks the fold against Clang both before and after extraction, and checks the
table, export, three `.modinfo` records, symbols and relocations against the ELF
object. Only the isolated core goes to C2Rust. This is a narrow Linux metadata
shape; ordinary arbitrary C files are not supported here. Matching single-object
groups in `sweep` can be classified `borrowed-rust-only`, never as a verified
public C ABI. See [the current validation status](SESSION.md).

`coverage.jsonl` accounts for every inventory path. `sweep.json` lists
dispositions for every object, including missing inputs and unresolvable
dependencies. A successful sweep means the report was written. It can and
should report blocked conversions. Check each per-group receipt. Groups can
overlap and must not be concatenated into a kernel. The snapshot and receipts
bind exact inputs, command records, object hashes, config and manifest;
these checks detect drift, not forgery or stale files predating the snapshot.
After changes, regenerate Kbuild outputs and take a new snapshot.

## Coverage and limits

The reference inventory contains **96,108 entries**, including 37,384 C
files. The later survey includes 709 `.o.cmd` records, including tools,
overlays, unlinked objects and the two extra CRC targets. Of **13** groups
with preprocessed input, three passed both public-ABI samples, one failed
timing, seven failed conversion and two lacked eligible prerequisites.
Another 589 C records need `.i` output. The inventory includes 36,768 C
paths unobserved by this queue. ELF symbols do not count inlines, inactive
branches, macros or all indirect calls. The survey is not a kernel-wide
function count or completion percentage.

The main backend accepts a closed integer subset. It checks definition
coverage, typed direct calls, unsupported linkage, missing exports, mutable
data, recursion, unresolved references, unwanted unwind sections and a set
of vector registers. It rejects a whole unit on an unsupported construct.
The Linux export split and two native math rules are narrowly matched.
The scalar AST cap is 96 MiB per unit. The experimental fold reader instead
uses a 512 MiB total stream budget and a 12 MiB per-declaration budget with
up to 64 KiB of read-ahead. Kbuild's GCC-specific headers also
produce Clang diagnostics. The independent comparator cannot deduce all C
input preconditions or prove absence of undefined behavior. VM serial logs
include firmware/IRQ diagnostics; the initial reference boot also fell back
after TSC/APIC timer calibration failures. Neither repeat reference boot nor
any candidate boot reproduced that fallback.

Start with [the migration record](evidence/7.3.8/migration.json),
[six boot receipts](evidence/7.3.8/stability.json) and
[the survey](evidence/7.3.8/survey/summary.json). Larger local artifacts
are described in [FILETREE.md](FILETREE.md). See [SESSION.md](SESSION.md)
for the exact resume point.

## GitHub metrics

[![TheAssFoundation GitHub metrics](https://raw.githubusercontent.com/TheAssFoundation/ass-reconnect/refs/heads/metrics/metrics.svg)](https://github.com/TheAssFoundation)
