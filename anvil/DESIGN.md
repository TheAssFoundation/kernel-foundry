# Anvil

**The conversion engine for Kernel Foundry. One whole function at a time, checked against the original C, never stopped by a single failure.**

Status on 22 December 2026: version 0.1, built and tested on Linux 7.3.8 (the `lab` configuration). Not installed anywhere. The older
Foundry Cycle controller (1.11.6) is untouched and still paused. Numbers in this document were measured in this checkout; where
something is designed but not built, it says so.

---

## 1. Why a new engine

The live journal of the old controller, 18–22 December (1,674 events, read without changing it):

| What the machine did | Count |
|---|---:|
| Model notes written to the ledger | 684 |
| Qualification boots attempted | 139 |
| Pauses | 92 |
| Qualifications blocked | 24 |
| Model proposals rejected for their form | 23 |
| Kernel functions converted | 7 of 24,565 |

All 24 blocks came from four signatures in the guest's serial output (a missing `EULER` line, reordered rounds, a PIT calibration
warning, a missing boot line). None of them was caused by translated code. Each one stopped the line.

The cause is structural, not a list of bugs:

1. **Models were asked to write questions and reviews, not code.** The conversions themselves (`lcm`, `crc7_be`, …) were hand-wired
   into the controller.
2. **Every invariant is a `demand(...)` that raises, and whatever raises pauses the lab.** One flaky boot, one oddly formatted answer
   or one changed file hash is a global stop that waits for a person.
3. **The only oracle was a full kernel boot.** Four boots per change cannot scale to tens of thousands of functions, and a boot says
   very little about whether one function is right.

Anvil keeps what was good (RAM builds in a capped scope, pinned inputs, evidence by hash, promotion on HOLD) and replaces the three
points above.

## 2. The design in one page

```
 corpus ──▶ census ──▶ oracle ──▶ translate ──▶ check ──▶ verified ──▶ (integrate ──▶ qualified)
 one build   every       the C      a model      compile,    kept with     batches, one boot per
 of the      function,   itself,    writes the   run, held-  its evidence  batch, bisect on failure
 kernel      whole       isolated   whole fn     out, mutants                      [designed, simulated]
```

* **Corpus** (`anvil/bin/corpus`): the kernel is built once with LLVM in RAM. For each of the 593 C units, the exact preprocessed
  text and the exact compiler command are kept (142 MB compressed). Nothing else from the build survives.
* **Census** (`census.py`): the compiler's own parser (libclang) reads every unit and records every function definition as one
  complete unit: 35,840 functions (16,982 in `.c` files, 18,858 in headers). No text heuristics decide where a function begins or ends.
* **Oracle** (`oracle.py`): the original C of one function is made runnable in an ordinary process. The unit is compiled with each
  function in its own section and linked with garbage collection; whatever the linker still wants is fetched from the unit that
  defines it. If the closure needs assembly, hardware, or writable kernel state, the function gets a world of its own (below).
  The C is built twice, plain and with sanitizers; inputs on which the sanitized C misbehaves are outside the function's contract
  and are not used.
* **World** (`world.py`, `worlddrv.py`, since 0.5.0): for a function that cannot run alone. Kernel variables become inputs and
  outputs; objects behind the pointers the code follows are built from the compiler's layouts; a call into another file goes to a
  recording stub that answers from the input; privileged instructions (`cli`, `wrmsr`, `cpuid`, `in`, …) are trapped, recorded and
  stepped over. Compared are the result, all memory, and the calls with their order, arguments and the memory at the time of each.
  Moods (wild, calm, linked, small numbers) and a deep second attempt (one shared object per type beyond four pointers) are tried
  until the C itself runs cleanly. Both C builds keep objects at the same addresses, so code that hashes an address agrees.
  What still cannot run is set aside with the exact reason.
* **Translate** (`translate.py`, `context.py`): a model receives the whole function as written, the whole function after
  preprocessing, and the complete text of everything it refers to (static helpers whole, types, prototypes). It returns one whole
  Rust function. A repair is the previous whole answer plus the reason it was rejected. There is no patch format.
  Helper bodies have an allowance of their own, functions reached through a helper are named as callable, and constants of an enum
  too long to show are given with their values (0.3.1: before, a huge struct could push all three out and the model had to guess).
  The compiler's byte offset of every field the code names is listed too (0.4.1): without it one accepted answer *searched* the
  record for a neighbouring list to find its field.
* **Check** (`check.py`): `no_std` compile, exact C ABI, bit-for-bit agreement with the C on about 3,000 visible inputs and about
  1,500 hidden ones, and then a test of the test: damaged copies of the translation must be rejected by the same inputs.
* **Engine** (`engine.py`, `store.py`, `pool.py`): a durable queue of items and a supervisor that has no failed state (section 4).
  Input making and checking run in helper processes (0.3.2), so they use the whole machine and not one core.

## 3. What "verified" means, exactly

A function is `verified` when all of this held, and the evidence is stored by content hash:

1. The Rust compiles with `#![no_std]`, overflow checks on, and exports the same symbol with the same C ABI.
2. On every in-contract input, the Rust and the C print the same line: return value, a hash of every byte the function was allowed
   to write, a flag if it wrote outside its buffers, a flag if it wrote through a `const` pointer. A returned pointer is compared as
   "argument N plus offset".
3. Where the C hits `BUG()` (the `ud2` instruction), the Rust must panic. Any other crash of the C marks the input as outside the
   contract.
4. The same holds on hidden inputs whose failures are never shown to the translator.
5. Single-edit damaged copies of the Rust (`<` to `<=`, `+1` to `+2`, …) are compiled and run. If the inputs cannot tell most of
   them from the real one, new inputs are generated around the constants in the translation and the C is asked again. If that is
   still not enough, the function is filed as **`weak`**, not as verified.

Added in 0.2.1 to 0.4.1 (24 December, "phase 3"), after a look at why 2,562 functions were weak:

* **Damage has to matter.** A damaged copy that compiles to the same machine code says nothing about the inputs and is not counted.
  Copies are damaged where the function does its work: whole statements are left out, inline-assembly instructions are swapped.
* **The C's own noise does not count.** Kernel bit operations are inline assembly, which the sanitizer cannot see into. The kernel
  announces the word they touch through its KASAN hook; the sanitized build gives that hook a body, so a bit number outside the
  bitmap drops out of the contract. The C is also asked again before each verdict: an answer it takes back does not count, and a
  result cannot be strong if more than half were taken back. Test memory sits in an area of its own.
* **Inputs reach further.** Byte buffers start off alignment half of the time, lists have entries, and when the C cannot take
  full-range integers, mostly small ones are tried (the contract records it).
* **Pointer shapes vary per input** (`vectors.shapes`): NULL here, a record pointing to itself there, a second object behind the
  first. The C decides which it accepts. Every function with pointer fields has to pass them, not only a weak one.
* **libFuzzer for what is still weak** (`fuzz.py`): it explores the original C for up to 12 s; its finds are answered by the C like
  any other input. `ZSTD_findFrameCompressedSize` went from 1 of 8 damaged copies rejected to 8 of 8.
* **Old results are judged by today's rules**, without a model: `anvil recheck` (new checker) and `anvil recheck --rebuild` (new
  inputs as well; each contract carries the version of its inputs).

Added in 0.5.0 (25 December): **all writable kernel data is state**, also where the kernel names the section itself (per-CPU data in
`.data`, boot-time data, data fixed after boot). The old check overlooked those: 44 of 14,753 stored results had such data
uncompared (`evidence/anvil-t3/audit.py`); they were judged again. Static keys are ordinary variables here (no jump labels).

It does **not** mean: linked into a kernel, booted, benchmarked, proven for all inputs, or reviewed for concurrency. Those are the
integration phase (section 7) and remain on HOLD.

## 4. Why the engine does not stop

The rule: *a problem belongs to the item or the resource that had it, never to the machine.*

| What happens | What the engine does | Who pays |
|---|---|---|
| A stage raises `Transient` (timeout, busy service, killed by the memory cap) | retry with growing delay, then park and revive later | nobody; the attempt is not charged |
| A provider reports a usage limit | that provider rests until its reset time; everything else continues | nobody |
| A tool is missing or broken (`Infra`) | that resource's breaker opens after three in a row, one probe item tests it later, success closes it | nobody |
| The C cannot be isolated honestly (`Unsupported`) | the item is set aside with the reason; it returns by itself when the engine's capability version rises | — |
| A model answers without code, or with code that fails any check | one attempt is used; the reason goes back to the model; after the route's attempts the next route starts from the C alone | the item, bounded |
| A stage has a bug (any other exception) | the item is parked; the traceback is stored once per distinct signature; if the same bug hits several items in a row the stage rests and probes | the item waits |
| A stage hangs past its lease | abandoned, item parked, fresh worker pool | the item waits |
| `kill -9`, power loss, reboot | every transition is one SQLite transaction; restart continues from the last committed step; a step that ran twice commits once | nobody |
| The owner's pause file exists | nothing new starts | — |
| The desktop is short of memory, or Unreal is running | fewer workers (down to zero for memory), automatically back | — |

There is no state in which the loop waits for a person, and no error that removes an item from the totals. The only global stop is
the owner's pause.

Tested (`anvil/tests/`, 24 cases): transient storms, an outage window, a usage limit, per-item bugs, a systemic bug that later gets
fixed, a hung stage, wrong return types and `SystemExit` inside a stage, a guard that itself throws, six seeds of random chaos, four
`kill -9` in a row, a reader that must not release leases, a late duplicate commit, and the integration bisector against culprits,
clashing pairs, flaky boots and a broken base.

One of these tests exists because the first real run found the bug: the `status` command reset work leases, so items ran twice.
The fix is in `store.py`, the regression test is `test_reader_never_releases_a_lease`, and commits are now compare-and-swap so a
duplicate can never matter again.

## 5. Results so far (measured here)

Corpus `lab`: Linux 7.3.8, x86-64, tinyconfig plus the lab options, clang 23.1.7. Built in 81 s.

| Step | Result |
|---|---|
| Functions found | 35,840 (16,982 in `.c` files) |
| In the tiers this version can express (integers and byte buffers), `.c` files only | 2,112 |
| …of which the C could be isolated and validated | 682 |
| …set aside, with a reason each | 1,430 |
| Live run: Claude Sonnet, 110 calls allowed, 2 min 27 s | 107 functions matched the C on every input |
| …strong after the test-of-the-test | **95 verified** |
| …filed as weak | 12 |
| First-attempt / repaired | 94 / 1 (of the 95) |
| Input comparisons behind the 95 | 401,604 (128,907 hidden) |
| Damaged copies rejected | 528 of 578 |
| Tokens (all 107) | 249 k in, 50 k out |
| Engine stops, holds or manual steps | 0 |
| Second live run: local 7B model (qwen2.5-coder), 100 calls, 3 min 48 s, 43 functions | 13 verified (5 only after automatic repair), 19 refused after four attempts each, 11 still queued, 0 stops |
| Crash test: the 107 stored translations replayed while the engine is killed with SIGKILL 8 times | same final state and same accepted Rust as the undisturbed run |

Why functions were set aside (the 1,430): 1,158 need a symbol that only exists in assembly, a linker script or live kernel state
(`current_task`, `boot_cpu_data`, per-CPU data, static calls); 169 do not run cleanly in a process under any input contract (MSR
access, port I/O); 57 read or write kernel globals; 32 return a pointer to a structure; 14 other.

The weak ones are informative: `ZSTD_findFrameCompressedSize` matched the C on 4,482 inputs, but no generated input was a valid
zstd frame, so 0 of 8 damaged copies were caught. A success rate that counted it would be the mistake paper 4 below describes.

## 6. The eighteen papers, as one design

What was taken from each, where it lives, and what was left out.

| # | Paper | Taken into Anvil | Where |
|---|---|---|---|
| 1 | TRACTOR benchmark (MIT LL, arXiv 2609.25121) and the second evaluation report | Generate the idiomatic Rust directly with a thin C-ABI boundary instead of cleaning up a mechanical transpile. Score per input and per function. Inputs with undefined behaviour are excluded and counted, never passed. Failures stay in the denominator. | default route; `report.py`; sanitizer-validated inputs |
| 2 | Understanding Integer Overflow in C/C++ (ICSE 2012) | The kernel's actual flags decide semantics (`-fno-strict-overflow`, unsigned `char`). The Rust is built with overflow checks on, so a silent difference becomes a visible panic. Inputs sit on every power of two ±1 and every width edge. | prompt rule 5; `vectors.boundaries` |
| 3 | SACTOR (ACL 2026) | Swap one function under the same caller and compare arguments, result and every observable write. | `driver.py`: one driver source, linked against the C or the Rust |
| 4 | Re-Testing LLM-Based C-to-Rust Translations (arXiv 2611.23839) | Hidden inputs the repair loop never sees. Compare every output. Count a divergence only where the C is defined. Test the check itself. Keep exactly what was accepted. | held-out set; mutants and the `weak` state; content hashes |
| 5 | C2SaferRust (arXiv 2501.14257) | Small units, verify after each, keep the original where they disagree. | one function per item; the C stays in the image until integration passes |
| 6 | Aliasing Limits on Translating C to Safe Rust (OOPSLA 2023) | Do not assume exclusive references at the boundary; test shared and disjoint inputs. | raw pointers in the signature; the driver sometimes passes one buffer for two read-only arguments |
| 7 | Scylla (arXiv 2412.15042) | Pointer plus length is a slice; test empty, one-past and interior cuts. | contracts (`governed`, `strings`); length set 0, 1, 2, …, 256 |
| 8 | Ownership Guided C to Rust Translation / Crown (CAV 2023) | Not yet. Functions that allocate or free need recorded stubs. | planned tier T3 |
| 9 | Translating C to Safer Rust / Laertes (OOPSLA 2021) | Compiler diagnostics go back to the translator verbatim, with line numbers corrected to its own text. Raw-pointer use is counted per function. | `check.compile_rust`; `raw_pointer_uses` |
| 10 | To Tag, or Not to Tag (ASE 2024) | Not yet. Unions arrive with structure arguments; the C layout is kept at the boundary. | planned tier T2 |
| 11 | Hayroll (PLDI 2026) | Macro and configuration provenance: the translator sees the function as written (macros intact) and as compiled (macros expanded). A corpus is one configuration; another configuration is another corpus. | `context.original`, `context.gather` |
| 12 | Towards Macro-Aware C-to-Rust Transpilation (LCTES 2025) | Same decision: translate the configured expansion, show the macro form for intent. | prompt layout |
| 13 | Translation Validation for a Verified OS Kernel (PLDI 2013) | Bind every claim to exact inputs: the preprocessed unit, the flags, the object. A digest proves identity, not behaviour. | corpus hashes; oracle built from the build's own `.i` |
| 14 | Kani (arXiv 2607.01504) | Planned gate for panic freedom. Today the object file is inspected for panic paths and the count is reported (`can_panic`). Kani is not installed on this host. | `check.externals` |
| 15 | Alive2 (PLDI 2021) | Planned: clang and rustc both emit LLVM IR, so loop-free functions can be compared symbolically after testing. Not built. | — |
| 16 | C-to-Rust Translation Validation at the LLVM IR Level / R2C2 (arXiv 2611.18036) | Not taken for the throughput engine: a checked refinement proof per function is a later, optional top tier for critical code. | — |
| 17 | Concurrency in the Linux Kernel / LKMM (ASPLOS 2018) | A process harness says nothing about locking or RCU. Functions whose closure touches preemption, interrupts, per-CPU data or `current` are exactly the ones the oracle sets aside. They need litmus-style checks. | planned tier T4 |
| 18 | Where Does the Performance Go? (arXiv 2610.23044) | After parity, not before: compare on the same workload, inspect optimised IR. Belongs to the benchmark phase. | not built |

The nineteen benchmarking references in `Kernel-Foundry-Research.md` (HEPScore, Kalibera and Jones, the ordering trap, …) are about
measuring speed fairly. They apply to the final benchmark and were not needed in the engine.

Left out on purpose: the ledger of model notes, the question queue, alternating reviewers, per-turn receipts, and every rule that
turns a formatting difference into a hold.

## 7. Integration (designed; the logic is built and tested against a simulated kernel)

`qualify.py` qualifies verified functions in batches. A clean boot qualifies the whole batch and doubles the next one; a failure is
first compared with the already-qualified base (if the base fails too, the harness is at fault and no function is blamed), then
bisected. In simulation, 2,000 good functions take under 20 boots, and each bad one costs about 2·log2(batch) boots.

Not built yet: the real backend. It needs (a) source surgery that removes one C function by the exact line range the census
recorded and declares the Rust symbol in its place, (b) the Rust-enabled kernel build from the existing lab, (c) a guest that runs
the function's stored vectors inside the kernel. The old lab's KVM tooling is the starting point.

## 8. Answers to the owner's questions

**"Only an entire function at a time." Right, with three refinements.**

1. *Let the compiler draw the boundary.* A function is what clang's parser says it is, read from the unit the build actually
   compiled. Text-based splitting is where fragments come from.
2. *Whole function plus whole context.* A function alone is not readable: it needs the definitions of its types, the bodies of the
   static helpers it calls (whole, too), and the prototypes of what it calls outside. Anvil sends all of that, and both views of
   the function (as written, as compiled). Size is not a problem: the median kernel function here is 404 bytes, the 99th
   percentile 6.6 KB, the largest 201 KB.
3. *Sometimes the unit is a small group.* A function and its private helpers are translated in one answer. Mutually recursive
   functions will have to be one item. More than half of all definitions (18,858 of 35,840) live in headers as `static inline`;
   they are functions too and are kept once, by where they are defined.

One caveat the census makes visible: after preprocessing, a function is specific to one kernel configuration. A translation
verified for `lab` is verified for `lab`.

**"Wouldn't it be faster with the scratch disk in RAM?"** For the compile-and-test side, yes, and Anvil already works that way: all
scratch is under `/tmp/opencode` (tmpfs) and is deleted per item. Measured: 28–30 MB of scratch in use with ten workers. The
kernel corpus build holds the unpacked source tree (about 1.6 GB) plus a small build tree in tmpfs for 81 seconds; its peak was not recorded. The model calls are not sped up by a RAM disk: a call takes 1–20 s
on the provider's side, the whole local check takes about 1 s. What is needed:

| | RAM |
|---|---|
| Anvil scratch, this configuration | well under 1 GB; the launcher caps the scope at 16 GB / 24 GB |
| Corpus build, `lab` | about 2 GB tmpfs (estimate from the tree size) |
| Corpus build, `defconfig` (estimate, not run) | 12–16 GB tmpfs |
| Durable state (on disk, not RAM) | 164 MB state + 231 MB object cache + 150 MB corpus for 2,112 functions |

The existing 32 GB tmpfs on a 64 GB machine is enough. Nothing needs changing.

## 9. What is next, in order of value

1. **Done in 0.2.0 (see `layout.py`): structure arguments.** Was: Structure arguments (tier T2: 8,117 functions in `.c` files). Generate instances from the compiler's layout, compare every
   field afterwards. This is the largest unlock.
2. **Done in 0.5.0/0.5.1: kernel state as an input (T3, T4), see `world.py`.** Open: page-table and `struct page` arithmetic
   (`virt_to_page`), memory at fixed addresses (APIC), variadic functions, state machines that need a real earlier state.
   A stub says what the function asks of others, not whether the others would have answered so.
3. **Done in 0.4.0: coverage-guided inputs for the weak ones** (2,562 weak on 24 December, 833 after). What is left needs
   structured objects several levels deep, concurrency (retry loops of atomics) or a machine-dependent instruction.
4. **The real integration backend** (section 7).
5. **Header functions** (18,858) through the same pipeline; **defconfig** as a second corpus.
6. Kani and IR equivalence as optional gates; the benchmark phase.

## 9a. Standing rules since 0.5.3 (the owner's, 26 and 27 December 2026)

- **No yes after three attempts: climb.** The routes in `config.json` are a ladder (Sonnet, Opus, Fable, Fable with research). A function
  remembers the rungs it used up (`tried`) and never repeats one; an exhausted function starts on the lowest unused rung when the ladder
  changes. A translator on a new rung starts from the C alone.
- **The last rung may do research (0.5.4).** A route with `research: true` gets web search and page fetch and nothing else, forty minutes
  per call, and the checker's last words to the translator below it. The checker decides as before, so research cannot make a wrong answer pass.
- **Every version tries the set-aside again (0.5.3).** The engine's capability name includes the Anvil version: a new version sends every
  set-aside function through the oracle stage again, without a model; what passes goes to the ladder.
- **Inputs that test more ride in an end piece (0.6.5).** The tier `vary` asks the C at check time about inputs whose last bytes (after the mark `ANVILGN1`) tell the driver to vary the bytes the contract does not name, to pass NULL for an argument, or to put the preempt counter at 0 or 1. Stored inputs never end in that mark, so they mean what they meant and no stored answer is remade. `ANVIL_VARY=0` leaves the tier out. Measured in `evidence/anvil-gen/results.txt`.
- **Two more ways to an input when no generated one runs cleanly (0.6.6).** Tried in this order, after the plain and the deep contract, and only then, so no stored oracle changes. (1) *Spare bytes around objects* (`world+room`, `world.roomy`): every object the test makes gets bytes before and behind it in the same buffer, zero in six of ten inputs and every byte its own value in the others; what is written there is compared like any byte. For functions that reach outside what the contract thinks an object is (a structure with its array behind it, a link whose containing structure lies before it). (2) *Recordings from a booted kernel* (`world+real`, `real.py`): if the lab's kernel was booted and the function's arguments and objects read at its calls (`evidence/anvil-real/record.py`, kept under `out/anvil/real/`), each recorded call becomes inputs: the recorded bytes ride inside the input (mark `ANVILIM1`) and are laid over the objects the driver made, each call with 48 different answers of the functions it calls. A recording on which the C stops here is a state the test could not rebuild and is left out; eight inputs that run are the minimum. A verdict on such a contract rests on a few real states, not on thousands of generated ones: the contract's name says so wherever the result is shown. Measured in `evidence/anvil-world2/results.txt` and `evidence/anvil-real/results.txt`.
- **Facts with their proof, in front of the translator (0.6.7, `facts.py`).** `anvil facts build` makes one card per function, without a model: may it sleep, which locks it takes and expects, every value it can return, what it changes, what it depends on besides its arguments (time, the processor, the running task, hardware, addresses), which configuration options shape it, and which lines use an interface that is easy to get wrong (664 interfaces with a hand-written note, each pointing at the definition this build compiles). Every answer names a file and a line; what nothing proves is written "unknown" and changes no verdict. The translator gets the card in its request and its folder, with the same lines for the helpers it translates along (request version 9). Without `anvil facts build` nothing changes. Two faults of the request found on the way are fixed with it (`context.py`): the function behind `__attribute__((cleanup(fn)))`, which ends every `guard()`, `scoped_guard()` and `__free()`, was never shown, so the translator had to guess what `preempt_enable()` at the end of a guard does; and helpers were shown six calls deep, which a system call's two wrappers and a guard's constructor used up (now nine). Built with it, measured and left OFF: stand-ins that answer only what the called function's own code can return (the contracts `+facts`; `ANVIL_FACTS=last` or `first`), and trap checks that read a translation without running it (`facts.lint`; `ANVIL_TRAPS=1`). `evidence/anvil-facts/results.txt` has every number: the kernel's own comments say what a function returns for 7 % of them and its context for 0.6 %; `+facts` gave none of 30 set-aside functions an input and, tried first, made the tests of 11 of 13 verified ones say less.
- **What the test could not see or could not compare (0.6.8).** Four changes from one evening's measurements (`evidence/anvil-seed/`, `anvil-decl/`, `anvil-vm/results.txt`). (1) *A stand-in for RDSEED and RDRAND* (`oracle.standin`, `driver.RD`): a function that asks the processor for a random number gave a different answer on every run, so every input was struck as unsteady and the function was set aside. After each link the two instructions are replaced, in the test program only, by a trap of the same length; the handler answers from a sequence that depends on the input alone (and says "no number" on some inputs, as the instruction may). `rdseed_long`: 3,000 of 3,000 inputs count, a translation without the instruction is refused. (2) *The sanitized build of the C is given no alignment promises* (`-fmax-type-align=1`, `SAN = 2`): it reported a misaligned access where the kernel's packed layouts are legal, and struck inputs for it. This outdates every stored oracle; they are made anew only by a run the owner starts. (3) *The trap check `decl`* (`facts.py`): a Rust declaration of a called C function with a wider return type than the C has (a `bool` or `char` read as 32 or 64 bits takes the unused upper bits of the register as part of the answer). Read from the text, for certain; over 32,382 stored translations 4 hits, all wrong declarations, no right translation refused. Like the other trap checks it refuses only with `ANVIL_TRAPS=1`. (4) *The second compilation as a check* (`check.second`) is off by default (`ANVIL_SECOND=1`): what it found was the case of (3), which `decl` names without a second compile. Also measured and not built into the engine: a judge inside the booted lab kernel (`evidence/anvil-vm/`), which runs a translation in the place of the C at real calls; it agrees with the checker on right translations and tells fewer planted defects (11 of 55 against 153 of 182), so it is a way for functions no test process can hold, at the strength of a weak result.
- **A thin test, a lost answer, a cut message, and what cannot be tested (0.6.9).** From one night's questions of the owner (`evidence/anvil-thin/`, `anvil-parked/`). (1) *A thin test gets spare bytes* (`oracle.thin`, `oracle.widened`): when the C gives one single answer and more than a tenth of the inputs are struck, the usual cause is a walk over a table that the test made one entry long. The oracle is built once more under the contract with spare bytes around every object, until now only a fallback, and that one is taken when the C gives more different answers there, or as many on a tenth more inputs that count. Of 108 such verified results 22 get the fuller test and all 22 stored translations pass it; 71 stay thin, because a walk only FINDS something when the entry fits the kernel's own data, which random bytes never do. `ANVIL_THIN=0` leaves it out. (2) *No answer is lost* (`driver.py`): a C function that writes wildly can overwrite the descriptor its crashing child reports through; the parent now counts the lines and writes `!sig 0` for the missing one. Two functions were parked for this. (3) *A long account shows both sides* (`check.account`): a refusal keeps 6,000 characters, and for a function with many calls the C's side filled them; now the start both share is cut in the middle and each side is shown from the first line that differs. (4) *A state for what no test can judge* (`untestable`, shown as "unverified: no possible test", `anvil notest`): a function whose answer is the state of the test program and not of its input (`native_save_fl` returns the processor's flags). Only a person puts a function there, with the reason; no run leases it.
- **Getting the untestable functions tested (0.7.0).** The owner's handoff of 31 December 2026 (`evidence/anvil-unt/`). (1) *What was already replayed*: answers of other files' functions and of privileged instructions come from the input (the tape): in/out, rdmsr/wrmsr/rdpmc, rdtsc/rdtscp, cpuid, control and debug registers, cli/sti/hlt, RDSEED/RDRAND. Kernel time reaches a function only through those, as whole numbers, and is compared exactly. (2) *What was missing and is built*: `pushf` (574 functions of the lab kernel save the flags with it: the test program's own interrupt flag leaked into the answer) and `lsl` (the vDSO's processor number) are rewritten at link time like RDSEED and answered from the input (`oracle.standin`, `driver.RD`, `worlddrv.emulate`). Not faked: popf, rdfsbase/rdgsbase, xgetbv, rdpkru, sgdt/sidt/str. (3) *A pointer to a number can be a table* (`contract.longer`, variant `+long`, also inside `world.roomy`): 64 elements where one was assumed, tried only when the C cannot be called cleanly otherwise. (4) *The category `unverifiable`* (`anvil/unverifiable.py`, `anvil unverifiable list|kinds|candidates|add|back|retry|settle`) replaces `untestable`: no test possible, apart from weak; each item keeps its kind (processor-state, no-c-body, no-steady-c, needs-the-kernel, no-input, other), the reason in words, and the version of the method that gave up. A new version (the capability string) sends them through the pipeline once more; what gets no real test comes back. (5) *The in-kernel judge says "on the paths that ran"* and lists the branch directions that did not (`evidence/anvil-vm/paths.py`, `OUT.paths.txt`). (6) *Trying unverifiable translations* (`evidence/anvil-vm/try_unverifiable.py`): only in a virtual machine, on a kernel built with KASAN (`kasan_kernel.sh`), at most 5 at a time, refused unless `ANVIL_TRY_UNVERIFIABLE=1`; a pass moves nothing. No part of the engine or a release calls it. A solver (KLEE 3.2) was tried on 40 functions without input and finds returning inputs for 18, but its objects are not the contract's: not built in.
- **A solver and a checker's database as sources of inputs (0.7.1).** (1) *Solver* (`solve.py`): for a function on which no generated input runs, KLEE (3.2, University of Illinois/NCSA licence, a separate program) walks Anvil's own test program with the input bytes symbolic; inline assembly is replaced by small models, the test's objects sit at the addresses they have natively, and KLEE's own memory is placed where no input byte can point. What it finds is only a candidate: ordinary runs of the plain and the sanitized C decide, and the accepted ones are varied (contract `+solved`, at least 24 accepted inputs). (2) *Smatch* (`smatch.py`; Smatch is GPL, run as a separate tool, its database read with sqlite): which values callers pass and which values a function returns. The rule is the owner's: **a hint, never the truth** (Smatch misses values that arrive through callbacks and fault handlers). So the values are shown on the fact card as unproven, and they only ever ADD inputs: a last checker stage (`check.known`) and a contract `+known` for functions nothing else ran on. The test's own inputs, the earlier stages and the file of kept telling inputs are identical with and without the hints; a test and a measurement guard that, after a first version that mixed the inputs in let two known-wrong translations through. Measured: 1 of 30 set-aside functions gains a test, no known-wrong translation more is refused; what keeps the pile out is whole kernel structures, not single values. `ANVIL_SMATCH=0`, `ANVIL_KLEE=0` switch them off.
- **What the code decides on (0.7.2).** The owner's patch for Smatch (`--facts`, kept as `evidence/anvil-smatch/smatch-facts.patch`, GPL-2.0-or-later; Smatch stays a separate program) writes one line for every comparison, case, mask, NULL check, write, call and return, with file and line. `smatch.build_facts` reads its database, matched on file and function. Two uses, both add-only: the card gets the decisions with the constants' names, the writes and the calls; and `smatch.decides` turns each decision into values to try (the value, one less, one more; each flag bit alone; NULL for a pointer the code asks; and the same for what called functions answer, fed to the stand-ins). Callers' values (stock) and decision values are merged per argument and field; where callers always pass an object and the code asks for NULL, most inputs follow the callers. `always-true` is Smatch's opinion and drops nothing. The values go into the checker's added stage (in about half of its inputs) and into the contract `+known`; the function's own test is unchanged. Measured: set-aside 1 of 30 (as stock), planted defects in the booted kernel 13 of 62 (stock 11), one known-wrong translation more refused of 251, none lost.
- **A return declared wider than the C's (0.7.3).** Caught twice. The declaration check (`facts._check_decl`, on by default, `ANVIL_TRAPS`) reads the Rust's `extern "C"` block against the table of return widths (`facts-rets.json`, made from the census when missing) and refuses before any run. The running test (`check.junk_problem`) links the Rust against a detour per narrow C function: the real C is called, then the bits above its width are filled with junk; a difference counts only if the same detour with zeros gives the right answers. It proves the harm where there is harm; where the Rust cuts or ignores the value it passes, so the declaration check stays the rule.
- **Walking the C to find its inputs (0.7.4).** The owner's idea and first code (`evidence/anvil-walk/`): run the C on nothing, catch every first touch of a page, write down what each line reads, writes, compares and calls, then set what a line looked at to something else until every place ran. That log is the manual. In the engine it is the tier `+walked` (`walked.py`, `walker/`), tried last, when every other contract and the solver gave no input. The walker never decides anything: its contract and inputs go through `oracle._vote` like all others, and the plain and the sanitized C say which count. For such a contract only, the test program (`worlddrv.py`) sets the x87 and vector registers before the call, lets an input say which user accesses fault (the kernel's exception table is followed, as `arch/x86/mm/extable.c` does), and puts the kernel variables it defines at the same address in every build, the Rust's included, so an address stored as a number means the same everywhere. Every other test program is byte for byte what it was (`evidence/anvil-walk/same_drivers.py`). Measured on 30 set-aside functions: a test for 3 before, 7 after. What it does not reach: page addresses worked out by arithmetic, and functions on which no run of the walk returns. `ANVIL_WALK=0` off.
- **A stored result is never trusted across a change of the checker.** `recheck --rebuild --outdated-only` remakes the C's answers that an
  older driver made and judges the stored Rust on them (0.5.2).

## 10. Running it

Everything runs on the desktop from the repository root. State lives in `out/anvil/` (ignored by Git).

```bash
anvil/bin/corpus lab                 # once: build the kernel in RAM, keep the units       (81 s)
anvil/bin/anvil census lab           # once: every function                                 (4.5 min)
anvil/bin/anvil srcpack lab          # once: original source text for the prompts
anvil/bin/anvil add --tier T0,T1     # queue functions
anvil/bin/anvil run --until-idle     # or without --until-idle to keep going
anvil/bin/anvil status | report | faults | show KEY --code | export
anvil/bin/anvil pause | resume       # the only stop
python3 -B anvil/tests/test_engine.py && python3 -B anvil/tests/test_qualify.py && python3 -B anvil/tests/test_pipeline.py
anvil/bin/anvil recheck --states verified,weak [--rebuild] && anvil/bin/anvil run --until-idle --only new,check --no-revive   # no model
```

Translators and their allowance are set in `out/anvil/config.json` (`routes`, and per provider `concurrency` and `max_calls` per
run). When a run's allowance is used up the provider rests and the queue stays.
