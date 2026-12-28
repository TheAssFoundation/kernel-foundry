# Anvil phase 6: proof

Written 2026-12-27 for Anvil 0.5.5, Linux 7.3.8, x86-64, `lab` config, branch `research`. Ordered by the owner on 27 December 2026
("everything you just listed, make it as new phase"). Runs **alongside** phase 5 (verified functions in a booted kernel,
`~/Documents/to-do tasks/normal priority/HANDOFF Anvil Phase 5 Into the Kernel.md`); the owner chose that order.
Read first: this file, `anvil/DESIGN.md` sections 3 and 9a, `BACKLOG.md`, `SESSION.md`. Check every number against the live state.

## Goal

Three verdicts must each mean what they say:

- **verified**: wrong translations do not get this. Today two known-wrong functions have it (`choose_sched_idle_rq`, `kstrtol_from_user`).
- **weak**: the tests really could not tell the translation from a damaged copy. Today it also holds results whose only surviving copies
  are damage in code no valid input can reach.
- **set aside**: nothing known could make the C run by itself. Today it means only "the engine's guesses failed".

The original C stays the only judge. A model may propose (a translation, a precondition, a comment); only execution decides.

## The owner's decisions (27 December 2026)

| Question | Decision |
|---|---|
| Weak pile | Better inputs and more differential testing methods; not the ladder |
| Second translator | A fresh Claude session. Codex is not used any more |
| Who gets a second translation | All weak results, 500 verified ones, and every function another check raises doubt about |
| AI comment on a refusal | Every final no; alike ones share one comment |
| The reference index | For models to look things up: functions, pointers, what did not match. Plus the file tree |
| Host-tool functions (`scripts/`, `tools/`) | Taken out of queue and counts |
| Duplicate header functions | Merged into one record |
| Order against phase 5 | Alongside |

## Steps

Each step ends as a new Anvil version, so the set-aside pile and the stored results are tried again by themselves (rules of 0.5.3).
"No model" means processor time only.

| Step | What | Done when | Model calls |
|---|---|---|---|
| 6.0 Clean counts | Take host-tool functions out (A4-5); merge functions stored under two paths (A-REP2). Run stopped while the store changes; state copied first | Reports count kernel functions once; nothing deleted from the store unseen; counts before and after recorded | none |
| 6.1 Reference index | `anvil index`: one record per function (where its C is, signature, pointer roles of every argument, what it calls and who calls it, state, reason, who translated it, attempts, damaged copies caught) and one per mismatch (the input, the C's answer, the Rust's answer). `FILETREE.md` with Anvil first | A model or a person finds any function, pointer shape or mismatch with one search of one folder; the index is rebuilt by one command and says when it was made | none |
| 6.2 Coverage | Measure which lines of the C and of the Rust the stored inputs run. Sort every surviving damaged copy: in code the inputs never ran / in code only refused inputs run / in code that ran. Mark results with nothing to damage as trivial | Every weak result has its class; the numbers of the 60-function sample of 26 Dec are reproduced; trivial results are counted apart | none |
| 6.3 Copy hunt | For each surviving copy: fuzz the translation against the copy (Rust against Rust). An input that tells them apart goes to the C; if the C accepts it, it becomes a stored input | On the sample, copies newly caught are counted; a copy in code that ran and survives the hunt is recorded as "no difference found", with the time spent | none |
| 6.4 Edge inputs always | The edge-case inputs and the offset check run for every result, not only weak ones (A5-4) | `choose_sched_idle_rq` and `kstrtol_from_user` are refused; every other result is judged again and what moved is listed | none |
| 6.5 C against itself | The original built by two compilers at two optimisation levels. An input on which the C disagrees with itself is no evidence for or against a translation | Such inputs are flagged and left out; functions that have only such inputs are listed | none |
| 6.6 Real inputs | Boot the lab kernel in the virtual machine of phase 5, record the arguments functions really get, replay them as inputs | Recorded inputs exist for a counted set of functions; set-aside functions whose C runs cleanly on them go to the ladder | none |
| 6.7 Second translation | A fresh Claude session translates again without seeing the first answer. Both Rust versions run on millions of random inputs; disagreements go to the C | Disagreement rate for weak and for the 500 verified; every verified result shown wrong goes back; if the sample finds any, the owner decides about widening | about 3,700 now (weak + 500), plus the doubted ones |
| 6.8 The exact issue | A model reads a refused function's own history (C, refusals, inputs that differed) and writes two or three sentences: what went wrong, what would be needed. Stored with the function, shown by `anvil show`, counted by kind | Every exhausted function has one; every distinct set-aside reason has one; weak results get theirs from step 6.2's class. The comment never changes a verdict | a few hundred |
| 6.9 Set aside, tagged | Every set-aside reason names who could change it: the engine, better inputs, or nothing known. The best failed attempt (which inputs crashed, what the sanitizer said) is kept | The pile is three counted piles; "nothing known" is a claim per function with its evidence | none |
| 6.10 Proposed preconditions | For "no inputs under which the C runs cleanly": a model proposes what must hold (this pointer is never null, this struct is filled in). Accepted only if the original C then runs cleanly under the sanitizers | Functions rescued are counted; a proposal the C does not confirm changes nothing | one per function tried (trial of 100 first) |
| 6.11 Proof for small functions | Loop-free functions on plain numbers: a solver compares C and Rust for all inputs. A new state above verified: proven | Trial on 50; if it works, every eligible function is tried and counted | none |
| 6.12 Fewer wrong first answers | Verified helpers are handed to the translator instead of being written again; functions of one shape (the four stat calls) are translated as a family; the input shown in a refusal is made as small as possible | Attempts per accepted function before and after, on a counted sample | none extra |

Order (with the review above): 6.0 and 6.1 first (everything after reads the index and wants honest counts), then 6.2, 6.3, 6.4 together (the inputs work the
owner ordered second, A-IN1), then 6.8 and 6.9, then 6.5, 6.6, 6.7, then 6.10, 6.11, 6.12. Phase 5 boots go on beside it.

## Review of 27 December (browser session), all five adopted by the owner

Each was checked against the live state before the owner decided.

| Proposal | Checked | What changes |
|---|---|---|
| Host functions out first | 300 stored functions come from 18 units built without `-D__KERNEL__` (modpost, kconfig, relocs, sorttable, with the build machine's C library headers); 14 of 21 exhausted were these | **Done 27 Dec** (`anvil hostout`): they are in the state `host`, in no count and no queue; `anvil add` skips those units (644 functions in the census). State before: `out/anvil/before-hostout/`. The other half of 6.0 (merging duplicates) is still to do |
| Trial of 100 before 6.7 | `fuzz.py` explores the C alone and only for weak results | New step **6.7a**: 50 weak + 50 verified. Fuzz the Rust directly against the original C on the same inputs, comparing the full answer; and a second translation of the same 100. Report what each finds that the other misses. The owner then decides about the roughly 3,700 calls of 6.7 |
| One-answer functions apart | 5,725 verified and 824 weak give one and the same answer on every stored input (it was 3,083 on 24 Dec) | 6.2 counts them apart: their inputs prove little, whatever the damaged copies say |
| Real-input trial early | 6,345 verified and 1,701 weak exist as function symbols in the lab kernel (`System.map`) | New step **6.6a**, right after 6.4: 50 such functions, arguments recorded in a booted kernel and replayed |
| "Verified, single-threaded" | by the names of what they call and the types they use, about 3,070 verified and 740 weak touch locks, atomics, RCU or per-CPU data (a rough count) | New step **6.4a**: a tag from the census, exact rule written down with it; phase 5 stresses the tagged ones |

## Several processors (owner, 28 December): where it stands

Every result so far was judged against `lab`, a kernel built for **one** processor (`SMP` off). Giving a virtual machine
more cores changes nothing for such a kernel. Done on 28 December:

- **`lab-smp`**: a second corpus beside `lab` (`anvil/bin/corpus lab-smp`): the same options, `SMP` on, `NR_CPUS=8`.
  616 units (lab: 593), 37,210 functions (lab: 35,840). `lab` is untouched; the stored results stay judged against it.
- **Booted with 8 processors, 3 of 3 boots** (`evidence/anvil-smp/boot.sh`, logs beside it): the guest prints
  "smp: Brought up 1 node, 8 CPUs". 8 is half of this machine's 16 threads. First try: 1 of 8 came up, because this tiny
  kernel has no ACPI and the VM's legacy processor table lists one processor per socket; the 8 are now given as 8 sockets
  (`first-try-1-socket/` keeps the failed logs). The image has no init: it stops after start-up, as expected.
- **How many results have different C under it** (`evidence/anvil-smp/compare.py`, `compare.json`; text after
  preprocessing, counters that move with anything taken out):

  | | verified (28,178) | weak (3,780) |
  |---|---:|---:|
  | the same, own text and everything it depends on | 11,590 | 952 |
  | own text the same, something it depends on differs (a struct, an inline helper, a macro) | 14,751 | 2,464 |
  | own text differs | 1,543 | 355 |
  | not in `lab-smp` at all | 294 | 9 |

  So 41% of the verified results are certainly the same function on a multi-processor kernel. The middle row is an upper bound: it counts a
  function whenever a struct it mentions changed anywhere, also in a field it never touches. The tighter number (is the
  compiled code of the function different?) is the next step, **6.5a**: compare the object code per function, then judge
  again against `lab-smp` every function that differs, before anything runs in a multi-processor kernel.
- Not done: nothing has been judged against `lab-smp`; phase 5's boots still use `lab` with one processor; 1,677
  functions exist only in `lab-smp` and are not queued.

## Trial 6.7a, additions of 28 December (owner)

Checked on the live state first:

| Addition | What is there today |
|---|---|
| `choose_sched_idle_rq` and `kstrtol_from_user` as known-wrong controls, on top of the 100 | Both are still **verified** (by Sonnet, 8 of 8 damaged copies caught, 0 fuzzed inputs, 0 extra inputs): good controls. A method that does not refuse both has not shown it can find a wrong translation, and its other results are read that way |
| A mismatch counts only if the sanitized C accepts the input | The rule already exists for stored inputs (`oracle.expected`: the plain and the sanitized run of the C must agree, or the input is no evidence). The trial uses the same function, nothing new |
| The fuzz time per function is fixed up front and stored with each result | Today it is one constant in the code (`fuzz.py`: 12 seconds, 400,000 runs) and a result stores only how many inputs the fuzzer added (`fuzzed`), not the time. The trial names its time before it starts and writes seconds and runs into every result |

## Look before building

The checker already records per result how many damaged copies were the same program (`equivalent`), how many inputs a fuzzer
added (`fuzzed`) and how many extra inputs ran (`extra`); `anvil/fuzz.py` fuzzes the original C and the link has a coverage
variant (`cov`). Steps 6.2 to 6.4 start from those, they do not start again.

Found while making the index (27 December): functions from the build machine's own C library headers (`/usr/include/...`,
for example `feof_unlocked`, `atol`) are in the store and are being sent up the ladder. They belong to step 6.0 and cost
model calls until it is done.

## Not in this phase

- Nothing installs a kernel. Promotion stays on HOLD.
- Weak results do not go up the ladder (owner's decision).
- No verdict is changed by a model's opinion, and no check is made weaker to move a number.

## What is owed first, from before this phase

When the 0.5.5 run has drained its queue: counts before and after for set aside and exhausted, what each rung rescued, the result
of the re-judging (AW-3), the measurement of copies caught only by hanging (AW-4), one evidence page.
