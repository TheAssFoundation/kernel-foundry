# HANDOFF: what to do with the parked and the weak pile

Kernel Foundry, Anvil 0.7.5, queue empty on 2 January 2027: verified 29,080, weak 4,091, set aside 1,302.
Read against `28f2369`. **I read code and evidence files. I ran nothing and did not see the store.**
Second version, 2 January: Part W is new (the walk first, 30-minute limits, hangs tracked, the translator reads the walk).

The aim is not a nicer number. It is to find the wrong translations that are hiding, and to give everything else a reason.

## Three things the repository already says

1. **"Transient" is the wrong word for at least one of them.** `ntp_drain_time_offset` was tried again on 31 December and failed
   the same way (`evidence/anvil-unt/ntp_drain_time_offset-again.json`), and it was parked again on 2 January at 00:19.
   The engine retries a transient 6 times, parks it for 10 minutes to a day, revives it, and starts over (`engine.py`, `park=(600, 86400)`).
   Nothing ever ends that. A fault that comes back the same way each time gets no verdict, for ever.
2. **Most of the plan for the weak pile exists and was never run.** `anvil/PHASE6.md`, decided by the owner on 27 December:
   6.2 (sort by coverage), 6.3 (hunt the surviving copies), 6.7 (second translation), 6.11 (proof for small functions).
   `SESSION.md` lists them as open since then; the engine work came first. With nothing waiting, this is their turn.
3. **A better test finds real mistakes.** `evidence/anvil-unt/unsteady-589-summary.txt`: 589 old results on a test made today:
   399 strong, 152 weak, **22 refused**. If the weak pile were like those, about 150 wrong translations sit in it. A hint, not a
   measurement: those 589 were a different kind of weak.

## Part W: the walk goes first, once, and the translator reads it (owner, 2 January)

The owner's reason: for these functions nobody knows what the C wants. There is no manual, and smatch only helps so far.
The walk is the one tool that makes the C say it. So for the stubborn piles it is the first thing tried, not the last.

What the code does today (`anvil/walked.py`, `oracle.py` line 580, `anvil/walker/`):
- The walk is the last tier. It runs only when every other tier gave no input. Weak and verified results were never walked.
- One walk gets 120 s (`walked.SECONDS`). Many do not finish: the trial of 30 shows "ran 23 of 108 places", "234 of 327".
- Its report (what each line read, wrote, compared and called, how the runs ended) is used to make inputs and then thrown
  away with the work folder. `translate.py` and `context.py` never mention it. **The translator has never seen a walk.**

**W1. Thirty minutes instead of the short limits, and every hang gets a name.** One setting for this pass (the crab names it),
stored with each result. With it, every limit on *the function's own code running* is 1,800 s:

| Where | Today | Note |
|---|---|---|
| the walk, `walked.SECONDS` | 120 s | |
| the solver, `solve.SECONDS` | 40 s | the real limit is `INSTRUCTIONS` (60 million) and `--max-solver-time=2s`; the clock alone changes nothing, raise them together |
| the hunt, `fuzz.SECONDS` | 45 s | `RUNS` (150,000) ends it first; same |
| the test programs, `oracle.run_driver` | 25 to 600 s, 60 by default | the source of "the C driver did not answer every input" |

Limits on tools (clang, rustc, nm, objcopy) stay as they are: a compiler that takes 30 minutes is a fault, not a slow function.

Two rules end a walk before any clock, so a longer clock alone may buy nothing:
- `push.py`: "twelve in a row without a new place: enough".
- `harness.c`: `alarm(1)`. A single run that takes more than a second counts as "never ends".

So each walk stores **which rule ended it** (every place ran / twelve without a new place / the clock), and how many single
runs never ended. If most walks end on the twelve, that rule is the one to loosen, and the handoff says so with the numbers.
Each single run that never ended is run once more with 60 s: if it returns, one second was too short.

**A hang** is anything that reaches the 1,800 s. It is written down, never lost: function, step (walk, solver, hunt, C test
program, sanitized C, Rust test program), what was in hand (the walk's setting, or the number of the input), Anvil version, date.
One list, shown by `anvil report` as its own part. A function that hangs gets the reason "hangs in STEP" and is set aside with
it. It is not a transient: it does not go round again (A4).

Trial before the full pass: the same 30 keys as before (`evidence/anvil-smatch/trial-keys-30.txt`), 120 s against 1,800 s, on a
quiet machine. Result per function: places reached, what ended the walk, seconds, did it get a test. Then the cost is known.
**Worst case for the full pass, not measured:** 4,091 weak + 1,302 set aside, each the full half hour, is about 2,700 hours
of walking; twelve at once is about nine days. The trial says how far from that the real number is.

**W2. Walk the stubborn piles once, and keep the report.** Weak, parked, and the set-aside ones whose reason is about inputs
("no input contract", "too few inputs count"; not "does not compile", "signature"). The walk's files (`walk.json`, `plans.json`,
`walked.json`, the report) are stored per function under the hash of its C, so one walk serves the test and the translator,
and a retry does not walk again. A new C text or a new walker version makes a new walk.
For a weak result the walk's inputs are *added* to the ones it has. Nothing Anvil already tries is dropped (the rule in `walked.py`).

**W3. The translator reads the walk.** A new file in the folder (`translate.dossier`, next to `facts.txt`) and a part of the
request (`build_prompt`), `PROMPT_VERSION` 10. From `report.py`, in this order, cut to fit like the facts are:
1. how the runs ended: the values returned, and where a run stopped (bad address at line N)
2. each decision: the line, and the values that were compared there
3. each object: which bytes a line read and which it wrote
4. the calls made, with what was passed
5. the lines **no run reached**, by number
6. three or four whole runs: this input, these lines, this answer from the C

The heading says what it is: "Seen on N runs of the C. X of Y places ran. What is not listed was not seen; it may still
happen." It stays a hint. The C is still the only judge, and the test does not change.

**Does it help? Measured, not assumed.** 50 functions from the weak pile with a stored walk, each translated twice from
nothing: once with the walk, once without, everything else the same. 100 calls. Counted per arm: verified, weak, refused,
calls per function, damaged copies told. Then the planted controls with the walk in the request: none of them may pass.
One thing to look for by hand in ten of them: code for a line the walk never reached that is only a guess or a stub.
If the walk arm is clearly better, it becomes the normal request for every function that has a walk, and the owner decides
about translating the weak pile again with it.

**Done when** the trial of 30 and the trial of 50 are written down with their numbers, every hang is in the list, the frozen
controls are no weaker, the suites pass.

## Part A: the parked ones (small, first)

**A1. Count.** `anvil/bin/anvil report`, the part `parked_why`. Write the numbers down.

**A2. Ask each one three times, alone, on a quiet machine.** The tools exist: `evidence/anvil-parked/diag.py KEY...` (how many
answers came, how it ended) and `where.py KEY` (which input loses its answer). On the night of 1 January the processor was at
94 to 98 % from game tests and kernel builds while Anvil ran, so some time limits may simply have run out.

| What the three runs show | It is | What happens |
|---|---|---|
| Passes now | load | nothing to fix; it goes through on the next run |
| Stops at the same input every time | not transient | A3 |
| Different each time | the C wavers | the existing reason "no steady judge" |
| A tool failed (clang, rustc, memory) the same way each time | an engine fault | named and fixed, or set aside with that name |

**A3. A lost answer is an answer the C took back.** `check.settle` asks the C again three times. One `!lost` (the test program
timed out or printed fewer answers than inputs, `oracle.run_driver`) and the whole function is thrown out as transient. Instead:
find the input where the answers stop, strike it like any other answer the C takes back (`~`, counted in `unstable`), and ask the
rest from the next input on. More than forty such inputs, or more than the share `UNSTEADY` allows: "no steady judge", as today.
The same in `check.py` near line 930 (extra inputs).

**A4. A backstop in the engine.** Parked three times in a row with the same reason: it is set aside with
"keeps failing the same way (3 times): …". It comes back with a new version like every set-aside function. No more endless rounds.

**Done when** nothing is parked without a class, `ntp_drain_time_offset` has a verdict, the frozen controls
(`anvil/controls/planted.json`, `not-wrong.jsonl`) are no weaker, the suites pass.

## Part B: the weak ones (a funnel, cheapest first)

Steps B0 to B2 call no model.

**B0. Sort them (PHASE6 6.2).** One class per weak result, stored in the index:
- the C wavers (the reason says so already)
- every input gives the same answer (the test says little, whatever the copies do)
- for each surviving damaged copy: its edit sits in code **no input ran**, code **only struck inputs ran**, or code **that ran**

Parts that exist: the C variant `cov` (`oracle.py`), the Rust coverage flags (`fuzz.RUST_COVERAGE`), the count of copies that
were the same program. On 26 December, by hand on 60 functions, 3 of 4 survivors sat in code no input ran. Reproduce that number first.

**B1. Hunt the copies in code that ran (6.3).** Fuzz the translation against its surviving copy, Rust against Rust, for a fixed
time that is stored with the result. An input that tells them apart goes to the C. If the sanitized C accepts it, it becomes a
stored input: now the copy is told, or the translation is shown wrong. If nothing tells them apart in that time, the copy is
recorded as "no difference found" and no longer counts against the test, like the copies that were the same program.

**B2. Aim at the lines nobody ran.** Part W has walked these functions already. What is left here: the lines B0 found unrun
*and* the walk did not reach. They are the goal for the solver (`solve.py`), which today only works when no generated input
runs at all, and for one more walk that starts from the runs that came closest. With the limits of W1.
Trial on 200 first: how many become verified, how many refused, seconds per function (the solver took 10 to 140 s in `solve-150.txt`).

Then `anvil recheck --states weak` and a run, and the list of what moved per function.

**B3. A second translation for what is still weak (6.7, trial 6.7a first).** A fresh session gets the C, and the walk if W3
showed it helps, and never sees the first answer. The walk comes from the C, not from the first translation, so the two
stay independent. The two Rust versions are fuzzed against each other.
- They differ, and the C accepts the input: one is wrong, the C says which.
- They differ where the C cannot be asked: a list "disputed", with the line. This is the only check here that says anything
  about code no input reaches.
- They agree: the result stays weak, with the mark "two translators agree".

**The owner decides before calls are spent.** Trial: 50 weak + 50 verified, as 6.7a says, with its two known-wrong controls if
they are still stored as verified, else the planted set. One call per function. Then the owner decides about the rest.

**B4. Proof for small functions (6.11), last, trial of 50.** Loop-free, plain numbers, no inline assembly: KLEE is wired in
already; C and Rust in one program, all inputs at once. A state above verified. Only if the trial works.

**What is left after B3** is the final weak pile. Every function in it says why: "the C wavers", "no input reaches line N, two
translators agree", "disputed". That pile goes to the test in a booted kernel, which is another handoff.

## Rules for every step

- Store copied first. Stored results change only through `anvil recheck` and a run.
- Each new check is measured on the frozen controls before it touches the store: the planted mistakes caught, no right one refused.
- Fixed times and seeds are stored with each result.
- Whatever is shown wrong goes back to the ladder with the failing input, and is logged with its Rust (`anvil explain`).
- After each step: what moved, per pile and per function, and what was not checked.

## Order

| | What | Model calls | Needs the owner |
|---|---|---|---|
| W1 | 30-minute limits, the list of hangs, trial of 30 | none | no |
| A | parked ones get a verdict | none | no |
| W2 | walk the stubborn piles once, reports kept | none | a word before the full pass, with the trial's cost |
| W3 | the translator reads the walk, trial of 50 | 100 | asked for on 2 January; the rest of the pile: yes |
| B0 | sort the weak pile | none | no |
| B1, B2 | hunt, and aim at unrun lines | none | a word before the recheck run |
| B3 | second translation | 100 for the trial, then up to one per function left | yes |
| B4 | proof trial | none | yes |
