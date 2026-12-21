# Kernel Foundry handoff · 19 December 2026

**Branch `research` · Linux 7.3.8 · x86-64 · promotion HOLD**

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

## 2026-12-21 · Interrupted batch recovery

Staged against 207206d matching the installed controller and dashboard. Stock rejected a stopped 99-turn snapshot. Explicit retry of the matching interrupted claim preserved the entire batch through turn 100 and restart in isolation. Tests used fake clients. No live run or installation. See out/resume/final/review.html. Keep separate from research branch model evidence until integration review.
