# Kernel Foundry session — 2026-12-13

**Stage:** Phase 3 research prototype; first dependency-aware survey. Branch
`research`, last implementation checkpoint `a298080`. Partial handoff. No
release, approval, push, installed kernel, running guest or ongoing job.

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

## Resume

1. Check and atomically claim `~/Documents/RustOS/THE RUSTORATION PROJECT.md`
   in the shared ledger. From here run `python3 -B lab/archive.py` then
   inspect `evidence/7.3.8/survey/summary.json`. Local CLI: `tools/foundry`.
   Raw queues point at the deleted RAM workspace and are historical evidence;
   take a fresh inventory/queue before new configured checks.
2. First implementation blocker: the full CRC and bsearch `.i` streams
   exceed the 96 MiB Clang AST cap. GCC-only header constructs also produced
   Clang errors in the survey (`out/three-symbol-7.3.8/sweep.err`). Start
   with `lib/crc/crc16.i`: use the retained input to develop bounded
   top-level declaration streaming or a typed frontend matched to Kbuild.
   Account for every definition and `EXPORT_SYMBOL` / `.modinfo` record.
   Reconcile against the retained C object and borrowed Rust implementation.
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
