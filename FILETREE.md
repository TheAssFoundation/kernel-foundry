# Kernel Foundry file tree

Anvil first (the method in use, 27 December 2026); everything from before is kept below as it was written.
To look up a **function**, a **pointer argument** or **what did not match**, do not search here: run `anvil/bin/anvil index` and read
`out/anvil/index/README.md` (see "Made by running Anvil").

## Start here

| Path | What it is |
|---|---|
| `README.md` | What Anvil is, where it stands, how one function travels, how to run it, what is not proven |
| `BACKLOG.md` | Every open request with what done means and the evidence so far |
| `SESSION.md` | Dated log; the top entry is the exact point to resume from |
| `anvil/DESIGN.md` | Why and how, measured results, the standing rules (section 9a), first use on a machine (section 10) |
| `anvil/PHASE6.md` | Phase 6, proof: steps 6.0 to 6.12, the owner's decisions of 27 December |
| `anvil/PHASE7.md` | Phase 7, the safe pass: from all-unsafe translations to about 15% trusted code |
| `REPRODUCE.md`, `kit/` | Work order for another machine or agent to check, repeat and boot the results (numbers of 0.5.1); `kit/kit.py` checks and queues, `kit/expected.json` values measured here, `kit/sample-*.txt` fixed samples |
| `Kernel-Foundry-Conversion-Plan.md` | Long-range plan, phases 5 to 8 |
| `~/Documents/to-do tasks/normal priority/HANDOFF Anvil Phase 5 Into the Kernel.md` | Phase 5 work order (outside the repository) |

## Anvil: the engine (`anvil/`)

| Path | What it does |
|---|---|
| `bin/anvil` | Runs any Anvil command in a capped systemd scope with RAM scratch. Always start Anvil through this |
| `bin/corpus` | Builds one kernel configuration with LLVM in RAM; keeps each preprocessed unit and its command |
| `__init__.py`, `__main__.py`, `cli.py` | Version, entry point, `census` and `srcpack` commands, where a corpus lives |
| `commands.py` | Every other command: add, run, status, watch, dash, show, index, facts, report, export, recheck, retry, prio, pause, resume, faults, gc |
| `engine.py` | Supervisor: fault classes, breakers, backoff, parking, leases; set-aside functions come back when the capability name changes |
| `store.py` | SQLite items, events, fault ledger, content-addressed blobs (`out/anvil/state/`) |
| `pipeline.py` | The life of one function: free step, the ladder of routes, checker; default config; "a new version tries the set-aside again" |
| `translate.py` | The prompt, reading a reply, the translators (Claude with tools off; the research rung with web search and fetch; Ollama; recorded answers), what a translation may call |
| `context.py` | Everything a translator needs to read one function: original text, preprocessed text, declarations |
| `corpus_collect.py`, `census.py` | Capture a finished kernel build; describe every function as one unit (signature, calls, tier) |
| `contract.py`, `layout.py` | How to call a function legally (which pointer is a string, which length governs which buffer); record layouts from the compiler |
| `vectors.py`, `fuzz.py` | Visible and hidden inputs; libFuzzer on the original C for functions still weak |
| `driver.py`, `worlddrv.py` | The C test driver shared by the C side and the Rust side; the driver for a world of kernel objects |
| `world.py` | What a function reaches (variables, objects, calls) and the world built for it |
| `oracle.py` | The free step: isolate the original C, validate inputs with sanitizers, record what the C answers |
| `check.py` | Judge a Rust candidate: compile, ABI, link, behaviour, hidden inputs, damaged copies, extra inputs |
| `pool.py`, `proc.py` | Helper processes for input making and checking; every external program with a time limit and its own process group |
| `index.py` | The reference index for models and people (`anvil index`) |
| `facts.py` | Fact cards (0.6.7): what a function does that its signature does not say, each answer with the file and line that proves it; the notes on kernel interfaces; rules for stand-ins (`+facts`); the trap checks (`lint`) |
| `factsrun.py` | The measurements that go with the cards: `anvil facts trial` (set-aside pile), `tests` (today's tests against tests with rules), `lint` (stored translations against the trap checks) |
| `qualify.py` | Many verified functions in one kernel image, bisecting to the guilty one (simulated backend) |
| `report.py` | Totals and quality numbers |
| `results/lab-7.3.8/` | 95 verified Rust functions of 22 December, each with its evidence |
| `tests/test_*.py` | engine (16), check (27), qualify (9), pool (1), world (10), pipeline (24, needs the lab corpus); `tests/replay/` recorded right and wrong translations; `tests/chaos_live.sh` kills the real pipeline repeatedly |

## Made by running Anvil (`out/anvil/`, not in Git)

| Path | What it is |
|---|---|
| `config.json` | The ladder in use (`routes`) and the allowance per run; `config-before-ladder.json` the one before 27 December |
| `state/anvil.sqlite`, `state/cas/` | Every function's state, history and events; the stored blobs (C answers, Rust, contracts) |
| `index/` | **The reference index**: `README.md` (start there), `functions.jsonl`, `pointers.jsonl`, `unmatched.jsonl`, `reasons.tsv`, `calls.jsonl`. Rebuilt by `anvil/bin/anvil index` |
| `corpus/lab-smp/` | The same kernel built for several processors (SMP on, NR_CPUS=8); nothing is judged against it yet |
| `corpus/lab/` | The kernel build Anvil works on: preprocessed units, census, symbols, `meta.json` (kernel 7.3.8) |
| `objcache/` | Compiled units for the test processes |
| `run.log` | Output of the runs |
| `weak-before/` | Copy of the state before the checker fixes of 26 December |
| `verified/` | What `anvil export` writes |

## Evidence (`evidence/`)

| Path | What it shows |
|---|---|
| `anvil-ladder/` | 27 December: the ladder, the research rung (`web-rung-live-check.txt`), the link fix seen live (`link-fix-live.txt`), counts before and after each switch (`counts-*.txt`), `config-ladder.json` |
| `anvil-weak/` | 26 December: why results are weak. `kit/` the kit written outside the lab; `breakdown-*`, `look-*` measurements; `aw2-*` 200 weak judged again; `aw3-*`, `aw3_compare.py` the re-judging after the fixes; `after-*.sh` the chains that ran it |
| `anvil-smp/` | 28 December: the multi-processor kernel. `boot.sh` and `boot*-smp8.log` (8 processors online), `compare.py`, `compare.json` (which results have different C under `lab-smp`), build and census logs, `first-try-1-socket/` (the boot that saw 1 processor) |
| `anvil/DECISIONS.md` | 29 December: the decision tree for everything outstanding after 0.6.0, with what five papers of 2026 say; recommended branch at each fork |
| `anvil/controls.py`, `anvil/controls/real.jsonl` | 29 December, A-CHK1: known-wrong translations the checker is run against (`anvil controls`); the file holds the real ones, one JSON object per line |
| `anvil/telling.py` | 29 December, A-WKIN1: a model names values that tell surviving damaged copies apart; the generator builds inputs around them (`check(last=)`), with a control arm |
| `anvil/doubles.py` | 29 December, A-REP2: one record per function in the store; `anvil doubles` shows the plan, `anvil run` merges at its start; what was removed is kept in `state/doubles-merged.jsonl` |
| `anvil/tests/test_doubles.py` | Tests of the one-spelling census (`census.single`) and of the merge |
| `anvil/cpus.py` | 29 December, A-CPU28: the processors a run may use (all but the owner's two cores); `python3 -m anvil.cpus` prints the list for the launcher |
| `anvil/tests/test_cpus.py` | Tests of it: 16 cores leave two with both threads, other machines, the setting |
| `evidence/anvil-address/` | A-ADDR1, A-PRE1: `review.html`, `again.py` (the 68 refusals judged again), `four.py` (controls newly accepted, input by input), `controls-0.6.4-*` (the known-wrong set), `accounts-0.6.3-run.txt` (what was wrong in the 61), `preempt_scan.py` and `preempt.json` (suspects) |
| `evidence/anvil-gen/` | A-GEN1 (0.6.5): `results.txt` (all numbers), `review.html`, `trial.py` (checker with and without the tier `vary` on stored results), `reach.py` and `own_call.py` (do the A-PRE1 suspects reach their scheduler call, and is it their own), `controls-vary0*`/`controls-vary1*` (known-wrong set without and with the tier), `suspects-*`, `verified-2`, `weak-2`, `tests-live.txt` |
| `evidence/anvil-written/` | A-WKIN2: `results.txt`, `trial.py` (a model writes whole inputs against surviving damaged copies, with a control arm), `weak-haiku-1`, `weak-sonnet-1`, `pilot-1` |
| `evidence/anvil-world2/` | A-WORLD2: `results.txt`, `causes.py` (why a set-aside function has no input: oracle rebuilt, failing inputs run alone with the sanitizer's report; trials ROOM, FRONT, NOLIB), `causes-400`, `no-input-316`, `room-*`, `nolib-null`, `final-316` (0.6.6 on the sample), `judge-room-30` (translations with spare bytes), `verified-066` (300 stored results with the changed driver) (json + log), key lists, `piles-1055.tsv` (key and pile at 10:55) |
| `evidence/anvil-real/` | A-REAL1: `results.txt`, `init.c` (workload run as init in the lab kernel), `record.py` (boots it under QEMU, breakpoints through the debugger port, arguments and object bytes), `replay.py` (plan of objects; recorded bytes laid over the test driver's objects; the C run on them), `stored.py` (plans for functions with a stored result), `stored_trial.py` (the tier `recorded` without and with), `stored-verified-200`, `stored-weak-150`, `plans-early`, `plans-more`, `recorded-early`, `recorded-more`, `boot-all-4`, `engine.py` (0.6.6: recordings into the store's folder, oracle as the engine makes it, model translation and check), `review.html` (evidence page for 0.6.6), `plans.json`, `recorded-1.json.gz`, `recorded-8.json.gz`, `replay-50`, `replay-348`, `oracle-8`, `room-153`, `final-451`, `judge-50`, `boot-*` (which functions are called), `kernel.sha256` |
| `evidence/anvil-facts/` | A-FACT1 to A-FACT4: `results.txt` (what was built, every number, what it does not show), `stats.json` (the cards of the lab corpus counted), `trial-30.*` and `trial-with-rule.*` (the set-aside pile with `+facts`), `six-with-a-pointer-rule.json`, `tests-24.*` (verified translations judged on today's tests and on tests with rules), `lint-archive.json` and `lint_archive.py` (the trap checks read over the 25,643 translations of the release of 26 December), `request-150.txt` (what the two fixes of the request add), `cards/` (five cards as the translator reads them), `keys-211.txt`; the same steps on the lab after the merge (A-FACT5): `merge-steps-lab.log`, `stats-lab.json`, `show-migrate_enable-lab.txt`, `lint-lab.*`, `trial-30-lab.*`, `tests-weak-200-lab.*` |
| `evidence/anvil-cpu/` | A-CPU28: `measure.sh`, the four control runs with 6 and 28 helpers, `README.md` with the figures |
| `anvil/pause.py` | 29 December, A-PAUSE1: the pause as a record (when, why, how, who, calling programs) and the log of every pause and resume |
| `anvil/explain.py` | 29 December, A-LOG1: the log of results shown wrong (`shown-wrong.jsonl`) and a model's account of each fault (`anvil explain`, `explained.jsonl`) |
| `anvil/controls/planted.json` | 0.6.3: the 170 verified translations (by content address) into which `anvil controls --planted` plants its 300 defects: the set stands still |
| `anvil/controls/not-wrong.jsonl` | controls that turned out not to be wrong (false alarms), with the reason; never fed to the checker as wrong |
| `anvil-controls/` | 29 December: `moved.py`, `moved-0.6.3.txt` (what the re-judging with 0.6.3 moved, per function, from the store's events); `controls-0.6.0.txt` (the first catch rate), `.json` (every control and its outcome), `.log`; 0.6.2: `controls-0.6.2-*.txt/.json` (the runs, `final-1/2` are the published ones), `the-38.txt` + `found11.json` + `refused-28dec.json` (the 38 refusals of 28 Dec judged again), `waver.py`, `more_look.py` (what extra comparison catches), `real-3-runs-0.6.2.json`, `accounts-0.6.2.txt` (a model's account of each fault), `explain-run.txt`, `self_stub.py` + `self-stub.json` (functions judged against a call to themselves), `controls-across-1/2` (trial of the `across` tier, 0.6.3), `counts-before-0.6.2.txt`, `run-0.6.2-stopped.log`, `run-0.6.3.log` |
| `anvil-info/` | 28 December, A-INFO1: `trial.py` (one first answer per function with the old or the new request, judged by the checker), `sets.json`/`keys.json` (the 86 functions), `haiku-old.*`, `haiku-new.*`, `result.txt` (the comparison), `config-before.json`, `config-info-first.json` (the ladder), `counts-before-0.6.0.txt`, `run-0.6.0-result.txt` (what the first 0.6.0 run did, by rung) |
| `anvil-vm/` | 30 December, A-VM1 (judging inside the booted lab kernel): `judge.py` (one boot to a function's real call, a snapshot, two runs from it, return value and all memory compared), `names-30.txt` (the 23 of the 211 the workload reaches), `c-with-itself-23.json`, `c-with-itself-23-irqoff.json`, `names-21.txt` + `empty-21.json` (a replacement that does nothing: is it told apart), `results.txt` `enter.py` (the stored Rust compiled for the kernel, written into the guest and entered in the place of the C), `names-verified-40.txt`, `rust-in-kernel-40.json`, `rust-in-kernel-2-where.json` (where the two told-apart functions differ). `rust-in-kernel-40x8.json` (8 real calls each), `plants-in-kernel-40x8.json` + `plants-kinds.json` (every kind of planted defect in the kernel). `translate_setaside.py` (the engine's request for a function that has no oracle, sent to Haiku; nothing stored), `translations-21.json` + `translate-21.txt`, `names-setaside-19.txt`, `setaside-in-kernel-19x8.json` + `setaside-in-kernel-3x8.json` (those translations judged in the kernel). `review.html` (the evidence page of the evening of 30 December: the owner's six choices, measured). `varied-in-kernel-40.json` (12 varied states at each real call, right Rust and planted defects).; A-LOG1 to A-LOG6 (the log as the judge): `trace.py` (the log of one call: branches, calls, writes, return, by stepping the unchanged code), `walk.py` (states pushed at the branches, the Rust against the log), `logged-in-kernel-40.json/.txt` (40 functions, planted defects, UNKNOWN branches), `logs-40/` (the C's logs and what the judge said to each refused file), `exam/` (the judge's exam: build_detached_freelist wrong and corrected, `result.json`) |
| `anvil-seed/` | 30 December, A-OR1 (the stand-in for RDSEED/RDRAND): `seed_check.py` (new oracles for the five functions around the instruction, the stored Rust and a Rust without the instruction judged), `seed-check.txt` (its output), `results.txt` (what was built and measured); `suites-0.6.8.txt` (every test suite on the lab with 0.6.8 in the checkout) |
| `anvil-parked/` | 31 December, A-PARK1 (the two parked functions whose C did not answer every input): `diag.py` (the stored test program built again and run four times), `where.py` (each input alone, to find the lost line), `after-fix.txt` (both answer every input after the fix in `anvil/driver.py`) |
| `anvil-thin/` | 31 December, A-THIN1 (thin tests get spare bytes, 0.6.9) and A-REL6 (`reproduce-A-0.6.9.log`: level A of REPRODUCE.md from a clean clone): `trial.py` (every thin verified result: the test as before, the fuller one, the stored Rust on both; stores nothing), `trial-102.json`, `.txt` (108 results: 22 fuller, all pass), `suites-0.6.9.txt` (all 15 test suites) |
| `anvil-unt/` | 31 December, A-UNT1 to A-UNT7 (the handoff "getting the untestable functions tested", 0.7.0): `unsteady.py` + `sum.py` (the 589 weak "no steady judge" results on a fresh test: `unsteady-589.json`, `unsteady-589-summary.txt`; the `.txt` is garbled by two jobs writing at once), `after-cpu-number-2.json`, `after-flags-4.json`, `pushf-verified-60.*`, `no-test-16-*`, `ntp_drain_time_offset-again.json`, `setaside.py` + `setaside-1940.*` (the whole set-aside pile under 0.7.0), `klee_try.py` + `klee-40.*` (KLEE trial), `vm-trial/` (the KASAN virtual machine trial of 5 and its control on the lab kernel), `suites-0.7.0.txt`. |
| `anvil-facts6/` | 30 December, A-FACT6: `trial.py` (Haiku once without and once with the fact card in the request, judged with the stored tests; nothing stored), `trial-lab.json`, `trial-lab.txt` (25 functions: 24 pass without, 20 with) |
| `anvil-decl/` | 30 December, A-MEM3 (c) (declarations of C functions with a wider return type than the C): `scan.py` + `scan.json`/`scan.txt` (first count over the store), `check-over-store.txt` (the final check `decl` of `facts.py` over every stored translation), `results.txt` |
| `anvil-mem/` | 29 December, A-MEM1: `mem_trial.py` (verified translations run with memory-error detection on the Rust side), `mem-trial-300.json`/`.log`, `result.txt`, `check-variant.patch` (the small change to `check.build_candidate` it needs); 30 December: `hits-verdict.txt` (the 104 reported functions, each looked at: the result), `hits.tsv` (one row a function), `hits/` (one file a function: sanitizer report, input in words, C, Rust), `hit-keys.txt`, `look.py` (rebuild with the report), `look_c.py` + `look-c.json` (the sanitized C on the same inputs), `look_one.py` + `look-one-1..5.txt` (C and Rust side by side with the C's machine code), `look_mix.py` + `look-mix.txt` (plain and sanitized C against plain and sanitized Rust: which half makes it differ), `trial2.py` + `trial2.json`/`.log` + `trial2-result.txt` (trials A-MEM2 and A-MEM3: the sanitized C with `-fmax-type-align=1`, and the plain Rust against the sanitized C), `mem-all-*` (the pass over all stored results) |
| `anvil-inputs/` | 28 December, step 6.4: `rejudge.py` (stored results judged again by the ordinary checker, read only), `controls.json` (the two known-wrong functions), `sample300.json`/`.txt` (300 random verified results) |
| `anvil-store/` | 28 December: empty blobs left by the power cut of 27 Dec. `repair-empty-blobs.py` (moves them aside, sends the functions that used them back to the start), `repair-1228.txt` (what it did). Test of the fix: `anvil/tests/test_store.py` |
| `anvil-safe/` | Phase 7: `count.py`, `count-1228.json` (how much of the verified Rust is unsafe, and why) |
| `anvil-phase6/` | Phase 6: counts before and after taking the host programs out, what moved (`hostout-moved.json`) |
| `anvil-p5/` | Phase 5 trial: 44 functions in a booted kernel (`spike.sh`, `spike.py`, `candidates.py`, `spike/`), checks of the plan, `fixes/` |
| `anvil-phase3/`, `anvil-t3/`, `anvil-t2/` | Review pages and measurements of phases 3 and earlier (records, worlds, the Fable trial of 24 December) |
| `anvil/` | Review page for Anvil 0.1 |
| `anvil-panel/`, `forge/` | The dashboard panel and theme: screenshots and video |
| `7.3.8/` | The first method's receipts (migration, boots, survey) |

---

# Earlier trees (kept as written)

## December 18 lab update

The [lab source guide](foundry-lab/README.md) describes the controller, installer inputs and reproducible checks. Start with [the current handoff](SESSION.md).

| Path | Purpose |
| --- | --- |
| `foundry-lab/cycle/` | Maintained controller additions, dashboard, build recipes, upgrade packer and tests |
| `foundry-lab/current/` | Assembled files for code review |
| `foundry-lab/ForgeLab/` | Original controller, guest, archive census and public proof records |
| `foundry-lab/kf-turns/`, `foundry-lab/lab-maint/` | Inputs used to recreate supported upgrade variants |
| `foundry-lab/testing/tools/` | Ledger and evidence tools |
| `foundry-lab/research/` | Diagnostic excerpts, TRACTOR inventory and benchmark plan |

## Earlier CLI tree

```text
kernel-foundry/
├── .gitignore                 Cargo targets and local artifacts
├── Cargo.toml                 Rust CLI dependencies and build profiles
├── Cargo.lock                 Dependency version and checksum lock
├── LICENSE                    GPL-2.0 license
├── README.md                  Usage, results, provenance and limitations
├── SESSION.md                 Build stage, verification and exact resume point
├── FILETREE.md                Project map
├── src/
│   ├── main.rs                CLI dispatch, pinned HTTPS fetch and hashes
│   ├── inventory.rs           Whole-tree JSONL records and dependency-aware diffs
│   ├── queue.rs               Passive Kbuild/ELF index and configured reference checks
│   ├── sweep.rs               Source-to-object coverage and bounded group trials
│   ├── stream.rs              Metered one-declaration-at-a-time Clang AST reader
│   ├── convert.rs             Clang inventory, exports, call closure, native rules and ELF checks
│   ├── c2rust.rs              Draft audit, typed reconstruction and C ABI wrappers
│   ├── lower.rs               Independent scalar AST lowering and prototype checks
│   ├── borrow.rs              Read-only table walk to safe Rust slice transformation
│   ├── borrow/
│   │   ├── configured.rs      Full .i declaration ledger, export and module checks
│   │   └── elf.rs             Match table bytes, symbols and relocations to the .o
│   └── verify.rs              Isolated signature-driven comparisons and CPU receipts
├── tests/
│   └── foundry.rs             Integration and rejection-path regressions
├── tools/
│   ├── ram                    Single-worker tmpfs/zram and resource guard
│   ├── pressure               Defer work under reclaim stalls or low headroom
│   ├── check-folds            Serial tests and CRC replay from pinned Kbuild inputs
│   ├── bootstrap              Pinned C2Rust build with private Clang dependencies
│   ├── keep-toolchain         Preserve verified private frontend and licenses
│   ├── refresh                Publish a hash-named local CLI build
│   ├── foundry                Run the active CLI in a capped user scope
│   └── replay                 RAM-first stage sequence and local receipt export
├── lab/
│   ├── linux                  Linux 7.3.8 configuration, build and experiment stages
│   ├── Kbuild                 Math object replacement and common initcall overlay
│   ├── Kbuild.x86             Exclude original x86 misc.o in candidate only
│   ├── exports.c              Kernel export metadata for the math symbols
│   ├── probe.c                Identical reference/candidate in-kernel oracle
│   ├── vectors.py             Strict extraction of 30 upstream math test vectors
│   ├── init.rs                Diskless Rust PID 1 and reboot
│   ├── boot                   Isolated kvmtool boot and console verification
│   ├── stability              Hash-checked image rebuild and repeat boot runs
│   ├── compare.c              Three-method Kbuild oracle and paired CPU harness
│   ├── verify.py              Live linkage, receipt verification and migration records
│   ├── folds.py               Pinned CRC extraction and isolated comparison orchestration
│   ├── fold_probe.rs          Test-only C calls, polynomial oracle and direct timers
│   └── archive.py             Offline check of committed evidence
├── evidence/review.html         Work-state investigation: summary, screenshots, accounting, owner decisions
├── evidence/work-state/         Render harness, capture script, generator and live read-only snapshot
├── evidence/7.3.8/
│   ├── inventory.json         Whole-tree summary, registry and config hashes
│   ├── migration.json         Per-method source, ABI, result, link and guest records
│   ├── candidate/
│   │   ├── candidate.rs       Exact generated three-function Rust source
│   │   └── candidate.json     Compiler flags, draft audits and implementation identities
│   ├── reference.members      Original math and x86 archive members
│   ├── candidate.members      Candidate math and x86 archive members
│   ├── reference.sha256       Reference stage input identities
│   ├── parity.sha256          Benchmark and candidate gate identities
│   ├── reference.boot.sha256  Original kernel and VM identities
│   ├── candidate.boot.sha256  Candidate kernel and VM identities
│   ├── reference.log.gz       Original guest console bytes
│   ├── candidate.log.gz       Replacement guest console bytes
│   ├── repeat-reference-{2,3}.log.gz  Two additional reference serial logs
│   ├── repeat-candidate-{2,3}.log.gz  Two additional candidate serial logs
│   ├── stability.json         Boot hashes, diagnostics and success markers
│   ├── vectors.json           KUnit source hashes and counts
│   ├── configured.json        Generated comparator vs Kbuild objects
│   ├── isolated.json          Generated comparator vs GCC -O2
│   ├── pairs.json             Larger oracle case count and raw timing pairs
│   ├── digit-loop/isolated.json  Failed initial square-root timing
│   ├── num-baseline.json      Failed initial digit-loop timing
│   ├── extended.json          Mixed BCD/num_digits independent trial
│   ├── trial-bcd-kbuild.json  Held BCD timing against actual objects
│   ├── survey/
│   │   ├── summary.json       Coverage totals, all 13 dispositions and full-report hash
│   │   └── group-00001/
│   │       ├── configured.json   BCD Kbuild sweep trial
│   │       └── independent.json  BCD GCC sweep trial
│   └── folds/{crc16,crc7}/    Same files for each independent library experiment
│       ├── receipt.json       Early trampoline-based timing and oracle results
│       ├── direct.json        Direct-call comparison and benchmark distributions
│       ├── direct-manifest.json  Rlib identity for direct calls before path remap
│       └── rust/
│           ├── borrowed.rs    Safe reconstructed slice library source
│           └── borrowed.json  Initial draft audit, artifact hashes and open gates
└── out/                       Ignored local deliverables; never needed for offline archive check
    ├── toolchain/             Bootstrap executables, libclang-cpp, license texts, SHA256SUMS
    ├── bin/                   Versioned CLI builds and kernel-foundry symlink
    ├── linux-7.3.8/           Initial two-symbol evidence and registry.jsonl.zst
    ├── three-symbol-7.3.8/    Larger configured inputs, drafts, objects, logs and snapshots
    │   ├── survey/            Full sweep.json, coverage.jsonl.zst and group evidence
    │   └── folds/             CRC cores, library builds, manifests and both timing variants
    ├── checked-folds.*/       Logs and any receipts produced by a retained-input replay
    └── checkpoints/           Dated backup of the owner brief before checkpoint notes
```

### Standalone Cycle 1.9.0

```
foundry-lab/standalone/
  control_test.py — Private controller rehearsal with deterministic provider processes and archived native evidence
  dashboard_test.mjs — Held retry, confirmation, manual request and Brave dashboard interaction over pipes with staged controller state and frame capture
  test-control — Regression and dashboard entry point using the original private base
  collect_inventory.py — Capture matching Kbuild records and ELF symbols in the RAM scope
  map_inventory.py — Replay GNU ld addresses and source identities into a candidate reference census
  src/inventory.py — Reference ELF and Kbuild object census, identity binding and conversion credit
  src/run_control.py — Evidence queue, per-function object checks and batch eligibility proofs
  src/work_state.py — Read-only work-state accounting: primary state, counts, sweep scope, progress, evidence, unlocked work and next action
  README.md — Migration, evidence and rollback procedure
  assets/index.html — Local dashboard with Cycle and bundle versions
  base.json — Pinned overlay inputs
  build.py — Build a private application tree from the verified 1.8.2 before-staged +181 layout.
  first_run.py — Private reset, first packet, verification race and provider error regressions.
  fixtures.py — Disposable test only. Exercise controller state transitions with synthetic serial records.
  migrate.py — Paused application upgrade. Never restores data over a live ledger.
  qualify-once — Single model-free run with pause restoration
  src/boot_diagnostics.py — Bounded observations about guest serial output. No recovery or validation decisions.
  src/bridge.py — Private controller operations. Calls share a drain lock. This process cannot resume the lab.
  src/controller.py — Worker, gate and HTTP control loop
  src/cycle.py — Qualification, series and build selection
  src/fresh.py — Owner-initiated clean starts. The journal is the commit point, even after a crash.
  src/guest_recovery.py — Keep failed checks in history, never as permanent work at the head of the queue.
  src/host.py — Host policy and deterministic experiment plans.
  src/journal.py — Append-only event and job history
  src/kft738_exchange.py — Local Foundry Lab 1.0 adapter for the KFT-738 tracker. One isolated invocation per operation.
  src/owner.py — The owner CLI and the private controller client.
  src/packets.py — Local diagnostic material has no power to grant a qualification.
  src/quiet_boot.py — Keep kernel startup, PID 1 and Euler serial output apart on every direct qualification boot.
  src/reconcile.py — Finish an interrupted local selection. Never append, replay Exchange or run a client.
  src/research_methods.py — Offline reading list. Each check is a Foundry proposal, never a verified observation.
  src/runner.py — Podman guest execution and strict serial validation
  src/standby.py — Local owner commands for one Foundry controller. No proxy or provider needed for manual qualification.
  src/turn_packet.py — Deterministic evidence packets and checked model responses for KFT-738.
  src/turn_worker.py — Isolated exchange and local client execution
  src/turns.py — Provider and turn budget management
  stage-test — Network-isolated controller rehearsal
  staged.py — Staged CLI, restart and qualification rollover checks
```

### TRACTOR pilot

```
foundry-lab/research/tractor/
  MIT-LICENSE — Massachusetts Institute of Technology corpus notice
  ZSTD-LICENSE — Zstandard line routine notice
  Pilot.md — Procedures, measurements and outstanding research
  Scoring.md — Foundry 1.8 input and reduction rules
  score.py — Independent per-vector verdict reducer
  test_score.py — Denominator and invalid-input controls
  direct.rs — Rust program and line pointer contracts
  pilot-pins.json — Source and draft digests
  pilot.py — Three routes and controlled wrong writes
  sqrt_checks.py — Bounded native and WebAssembly comparison
  linked.py — Rust-enabled source and final ELF checks
  ktap.py — Isolated KUnit output gate and synthetic controls
```

## Standalone 1.11.6

- `anvil/layout.py` — record layouts from the compiler for structure-pointer arguments (Anvil 0.2).
- `anvil/tests/replay/sigqueue_dequeue_pending.rs` — recorded translation for the record test.
- `anvil/pool.py` — helper processes for input making and checking (Anvil 0.3.2); `anvil/tests/test_pool.py` tests it.
- `anvil/fuzz.py` — libFuzzer on the original C, for functions still weak (Anvil 0.4.0).
- `anvil/world.py` — what a function reaches (variables, objects, calls) and the world built for it (Anvil 0.5).
- `anvil/worlddrv.py` — C test driver for a world: recording stubs, trapped instructions, comparison of memory and calls.
- `anvil/tests/test_world.py` — hand-made right and wrong translations for worlds; wrong ones must be refused.
- `anvil/tests/test_vary.py` — the tier `vary`: stored inputs keep their meaning, the preempt counter is put where one step decides, a translation without the reschedule call is refused, NULL and varied bytes.
- `anvil/tests/test_room.py` — spare bytes around objects (`world+room`): a function that had no input gets one, an offset into the spare bytes is judged, the room is bounded
- `anvil/tests/test_real.py` — recorded inputs (`world+real`): the recorded bytes are what the C sees, an end piece may follow, a damaged recording stops nothing, kept and found again
- `anvil/tests/test_written.py` — inputs in words and back; the tier in which a model writes inputs, with a stand-in for the model.
- `anvil/facts.py`, `anvil/factsrun.py` — fact cards and their measurements (0.6.7); written by `anvil facts build` beside the census: `facts.jsonl.zst` (every card), `facts-rules.json` and `facts-traps.json` (the small parts the helper processes read), `facts-meta.json` (counts).
- `anvil/tests/test_facts.py` — the cards: text reader, reader of return values (needs libclang), what spreads along calls, stand-ins by rule (compiles and runs the generated C), every trap check with a translation it refuses and one it lets through, the request for a function with a guard (needs the lab corpus).
- `anvil/tests/test_thin.py` — 0.6.9: what a thin test is, a table walk gets more than one entry, a long account still shows where the Rust parts from the C, every input has an answer when the C overwrites the test program
- `evidence/anvil-vm/paths.py`, `kasan_kernel.sh`, `try_unverifiable.py` — 0.7.0: the in-kernel judge's wording "on the paths that ran" with the list of branches not run; the lab kernel with KASAN; the switched-off-by-default trial of unverifiable translations in a virtual machine.
- `anvil/solve.py` — 0.7.1: inputs found by a solver (KLEE walks Anvil's own test program as LLVM bitcode; models for inline assembly; candidates validated by ordinary runs), contract `+solved`.
- `anvil/tests/test_solve.py` — 0.7.1: the assembly models, the text rewrites, and (with KLEE and the lab corpus) a function that gets a test only through the solver.
- `anvil/smatch.py` — 0.7.1: values from Smatch's database as hints: reader (`build`, `load`), hints for a contract, inputs made with them (`only`), the card's block (`render`). Smatch itself is a separate GPL tool, none of its code is here.
- `anvil/tests/test_smatch.py` — 0.7.1: value texts, address tags, hints only for what a contract names, the card says unproven, the test of a function and its kept-inputs file are the same with and without.
- `anvil/walked.py` — 0.7.4: the tier `+walked`: runs the line walker as a separate process, returns its contract and inputs; `ANVIL_WALK=0` off.
- `anvil/walker/` — 0.7.4: the owner's line walker as Anvil runs it: `harness.c` (first touch of every page caught), `walk.py` (build and one run), `push.py` (settings until every place ran; ends at the time limit), `dead.py`, `report.py`, `feed.py` (report to contract and inputs: registers, user memory, fixed addresses, objects behind arguments, replayed runs), `export.py` (writes `walked.json`), `cover.py`, `see.py`, `base.py`, `README.md`.
- `anvil/tests/test_walked.py` — 0.7.4: 8 tests of the tier (one on the lab corpus).
- anvil/patience.py: the long pass (ANVIL_PATIENT: 1,800 s limits) and the list of hangs
- anvil/tests/test_patience.py, test_lost.py: tests of the long pass and of lost answers
- evidence/anvil-piles/: handoff of 2 Jan 2027 (HANDOFF.md), trial_w1.py, w1/ (the trial of 30: run.sh, table.py, rows, hangs, table), controls-0.7.5/0.7.6, one_control.py, suites-0.7.6.txt, review.html
- evidence/anvil-walk2/: the owner's walker fixes (0.7.5): anvil-walker-fixes.patch and HANDOFF.md as sent, controls.txt, trial-30-fixes.json and trial-30-table.txt, same_drivers2.py, same_answers.py, judge_fresh.py with their results, suites-0.7.5.txt, no-input-keys-1281.txt
- `evidence/anvil-walk/` — 31 December, A-WALK1 to A-WALK6: the owner's patch as sent (`README.md`, `run.sh`, `harness.c`, `*.py`, `example-*`), `HANDOFF.md`, `anvil-walk.patch`; mine: `judge.py` + `judge-example.txt`, `gaps.sh` + `gap-controls.txt` + `gap-*.txt`, `loops-before.txt`, `loops-after.txt`, `same_drivers.py`, `three.json`, `trial-30-before.*`, `trial-30-after.*`, `trial-30-table.txt`, `suites-0.7.4.txt`, `review.html`.
- `evidence/anvil-smatch/` — 31 December, A-SM1 to A-SM6: `build.sh` + logs (the two passes, in the sandbox), `SMATCH-LICENSE`, `smatch_try.py` + `trial-keys-30.txt`, `trial-30*.txt/json` (30 set-aside functions), `vm_hints.py` + `vm-hints-40.json`, `smatch-in-kernel-40.*` + `count_vm.py` (planted defects in the booted kernel), `controls_fresh.py` + `controls-fresh.*` (known-wrong translations against fresh tests), `suites-0.7.1.txt`, `review.html` (the evidence page).
- `evidence/anvil-smatch/smatch-facts.patch`, `build-facts.sh`, `build-facts.out`, `facts-pass.log`, `facts-build.txt`, `facts-stats.txt`, `facts_db.py`, `facts.rst` — 0.7.2 (A-SF1): the owner's patch for Smatch (`--facts`, GPL-2.0-or-later), how it was built and run, its counts, its reader and its documentation.
- `evidence/anvil-smatch/trial-30-facts.*`, `vm-hints-40-facts.*`, `facts-in-kernel-40.*`, `controls-fresh-facts.*`, `suites-0.7.2.txt` — 0.7.2 (A-SF4): the three measurements with the facts in.
- `evidence/anvil-vm/ease_in.py`, `ease-in-60*.txt/json` — A-JUDGE1: the in-kernel judge on a seeded sample of 60 weak results.
- `evidence/anvil-vm/ease-in-60d.json`, `ease-in-60d-count.txt`, `control-40d.json` — A-JUDGE2: the same 60 after the judge's fixes, and the planted-defect control.
- `evidence/anvil-decl/panic_count.py`, `panic-count.*` — A-PANIC1: how many stored translations contain a panic the C does not have (a report).
- `evidence/anvil-run73/` — the run under 0.7.3 started 31 Dec 12:05 EST: counts before, recheck log, run log.
- `evidence/anvil-decl/junk_try.py`, `junk-try-300.*`, `suites-0.7.3.txt` — A-DECL1: declaration check and running junk test on 300 verified results plus the four; the suites.
- `evidence/anvil-unt/solve_try.py`, `solve-keys-150.txt`, `solve-150.json/.txt` — 0.7.1: the solver on a random 150 functions without a clean input.
- `anvil/unverifiable.py` — 0.7.0: the category `unverifiable` (no test possible, apart from weak): kinds, reason per function, `retry` when the method changes, `settle` afterwards.
- `anvil/tests/test_unverifiable.py` — 0.7.0: the category `unverifiable`: reason and kind kept, retried under a new method version, comes back when no real test resulted.
- `anvil/real.py` — inputs recorded in a booted kernel (0.6.6): what to read at a call (`plan`), one call packed for the driver (`image`), kept beside the store (`save`, `load`, `images`)
- `anvil/written.py` — an input as named parts (`parts`, `edit`, `describe`): the written form a model or a person can change (A-WKIN2).
- `evidence/anvil-t3/` — review page; `sample.py`, `gain.py` (coverage), `look.py`, `crash.py` (why inputs fail), `audit.py` (uncompared data), `same.py` (old benches, new driver), `prompt.py`, `trial.py` and trial results.
- `evidence/anvil-phase3/` — review page, before/after reports, sampling scripts and the Fable trial of 24 December.
- `BACKLOG.md` — open Anvil work with acceptance criteria.
- `evidence/anvil-t2/review.html` — review page for structure arguments.
- `foundry-lab/standalone/src/anvil_bridge.py` — reads `anvil dash`, starts, pauses and continues Anvil for the dashboard.
- `evidence/anvil-panel/` — review page, screenshots and video for the Anvil panel (Cycle 1.12.0).
- `foundry-lab/standalone/src/turn_worker.py` — CLI selection evidence.
- `foundry-lab/standalone/src/turns.py` — bind evidence and retry a matching interrupted attempt.
- `foundry-lab/standalone/src/reconcile.py` — recheck recovered model records.
- `foundry-lab/standalone/src/run_control.py` — compare batch identity with saved evidence.
- `foundry-lab/standalone/assets/index.html` — separate continuation from starting over.
- `foundry-lab/standalone/anvil_pause_test.py` — which lab pauses reach Anvil, the reason they carry, and that the lab lifts only its own (runs the real `anvil pause`).
- `foundry-lab/standalone/control_test.py` — exercise isolated retries and model evidence.
- `foundry-lab/standalone/dashboard_test.mjs` — capture the dashboard inside a fixture.
- `foundry-lab/standalone/stage-test` — stage a disposable copy for tests.

### Anvil 0.1 · whole-function conversion engine (22 December 2026)

```
anvil/
  DESIGN.md — Why, how, measured results, the 18 papers as one design, answers to the owner's questions
  __init__.py, __main__.py, cli.py — Package and command line entry (`python3 -m anvil` or `anvil/bin/anvil`)
  bin/corpus — Build one kernel configuration with LLVM in RAM; keep each preprocessed unit and its command
  bin/anvil — Run a command in a capped systemd scope with RAM scratch
  corpus_collect.py — Inside the build scope: preprocess every unit, record flags, config and symbol table
  census.py — libclang: every function as one whole unit, features, tiers, symbol index
  context.py — Original source text, preprocessed text and complete dependencies of one function for the translator
  contract.py — Candidate input contracts from a signature, the Rust C-ABI signature, ABI check
  vectors.py — Deterministic visible and hidden inputs: boundaries, the function's own constants, structured strings
  driver.py — Generator of the C test driver shared by the C side and the Rust side
  oracle.py — Isolate the original C in a process, validate inputs with sanitizers, record expected outputs
  check.py — Judge a Rust candidate: compile, ABI, behaviour, hidden inputs, damaged copies, extra boundary inputs
  translate.py — Prompt, forgiving reply parsing, providers (claude, codex, ollama, replay)
  pipeline.py — Stages and routes that connect oracle, translator and checker to the engine
  engine.py — Supervisor: fault classes, breakers, backoff, parking, leases; no failed state
  store.py — SQLite items, events, aggregated fault ledger, content-addressed artifacts
  proc.py — Every external program: time limit, own process group, tool faults classified
  qualify.py — Batch integration with bisection and a base-image control (simulated backend only so far)
  commands.py, report.py — add, run, status, faults, show, report, export, recheck, retry, prio, gc, pause, resume
  results/lab-7.3.8/ — 95 verified Rust functions, each with its evidence JSON
  tests/test_engine.py — 16 supervisor abuse cases including kill -9
  tests/test_qualify.py — 7 bisector cases against a simulated kernel
  tests/test_pipeline.py — End to end on real kernel functions with recorded answers (needs the lab corpus)
  tests/replay/ — Recorded right and wrong translations for the end-to-end test
  tests/chaos_live.sh — SIGKILL the real pipeline repeatedly and compare with an undisturbed run
evidence/anvil/
  review.html — Evidence page for Anvil 0.1 (summary first)
  make_review.py — Regenerates the page from live state
  tests.txt, chaos.json, report-claude.json, report-ollama.json, faults.txt — Captured outputs shown on the page
out/anvil/ (ignored) — corpus/, cache/ (kernel tarball), objcache/, state/ (main queue), state-ollama/, config.json
```

### Forge theme (23 December 2026)

```
foundry-lab/standalone/assets/mark.svg — Anvil logo used as the app-menu icon (installed by build.py)
evidence/forge/review.html — Evidence page for the Anvil theme, with screenshots and the test video
evidence/forge/forge.py — One-off script that converted the dashboard palette and inserted the logo and art
```

### Backup (23 December 2026)

```
tools/foundry-backup — Back up all Foundry and Anvil data with bup; `--if-due` for the 12-hours-of-use timer, `--list` to show backups
```

Added 2026-12-26:
- `Kernel-Foundry-Conversion-Plan.md`: roadmap for phases 5 to 8 (Astra, checked and corrected)
- `evidence/anvil-ladder/`: the owner's rule of 26 Dec, no yes after 3 attempts and the next model is asked (A-LAD1). `0001-ladder.patch` = the change to `anvil/pipeline.py` and its test, `config-ladder.json` = Sonnet, Opus, Fable; applied 27 Dec; `counts-*.txt` = state counts before and after the first run with it. `evidence/anvil-weak/after-run3.sh` starts that run.
- `evidence/anvil-weak/`: why results are weak (26 Dec). `kit/` = the kit written outside the lab (handoff, `weak_look.py`, `weak_breakdown.py`, `test_weak_look.py`, the 0-is-not-1 patch, its evidence); `breakdown-*.txt`, `look-*.txt/.json` = the tools run on the live state, read only; `patch-test-*.log`, `suites-both-patches.log` = the patch tried in a RAM copy; `ready/` = the two checker patches as applied on 26 Dec; `aw2-*` = 200 weak results judged again; `aw3-*`, `aw3_compare.py`, `after-recheck.sh` = the re-judging after the fixes and what follows it.
- `evidence/anvil-p5/`: phase 5 trial (`spike.sh`, `spike.py`, `candidates.py`, `spike/`), checks of the plan (`audit_astra.py`, `unseen_pointers.py`,
  `header-variants.json`, `unseen-pointers.json`), `fixes/` (patch, sabotage proof, second judgement)
- `REPRODUCE.md` — work order for an AI agent: check, repeat and boot the results on another machine; current status and known faults.
- `kit/` — for `REPRODUCE.md`: `kit.py` (checks and queues), `expected.json` (values measured here), `sample-300.txt`, `sample-live-30.txt` (fixed samples).
