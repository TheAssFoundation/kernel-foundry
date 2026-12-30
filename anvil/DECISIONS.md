# Anvil after 0.6.0: the decision tree (29 December 2026)

Made on the owner's order: "make a decision tree for the outstanding before we proceed and use websearch to get current
info to help your decisions". Numbers are the store's at 29 Dec, after the first 0.6.0 run
(`evidence/anvil-info/run-0.6.0-result.txt`). **(R)** marks the recommended branch.

## Where it stands

| Pile | Functions | What it means |
|---|---:|---|
| verified | 28,375 | matches the C on every input and the tests catch damaged copies |
| weak | 4,124 | matches the C, but the tests cannot tell it from damaged copies |
| set aside | 2,692 | the C cannot be run honestly on its own, so there is nothing to judge against |
| exhausted | 3 | every rung refused (2 of them can never match, see 4) |
| parked | 2 | the C test program did not answer every input |

What the run showed: judged again by the stricter checker, 38 of 28,390 verified results (0.13 %) were wrong (21 on
inputs, 16 on a field at the wrong byte, 1 on hidden inputs); 37 of them have a yes again, 24 from Haiku. Of the 26
that every model had failed, 24 now have a yes (9 verified, 15 weak). 57 million input tokens for those 64 functions.

## What others found this year (web, 29 December)

- **Re-Testing LLM-Based C-to-Rust Translations Against Their Original C** (arXiv 2611.23839, Nov 2026): 34 translators
  surveyed, 11 re-tested, all 11 shipped wrong translations their own check had accepted (86 of them). Only one of 34
  tests its own check; six report hidden inputs; none does both. Its advice: compare every output on inputs the repair
  loop never saw, feed the check known-wrong translations, release exactly what the check accepted, say how the check
  was tested. Anvil does the first two per function; it has no standing set of known-wrong controls and no published
  rate (step 6.7a).
- **What Passing Tests Fail to Reveal About Automated C-to-Rust Translation** (arXiv 2612.35176, Dec 2026): comparing
  behaviour alone misses memory errors that do not change the output; watching for runtime errors alone misses wrong
  outputs. Both are needed. Anvil runs the C under a sanitizer; the Rust side runs without one.
- **ENCRUST** (arXiv 2604.04527, Apr 2026): functions judged in isolation do not show mismatches between files; it keeps
  the raw-pointer signature in a thin outer function and gives the model a safe inner one. That is phase 5's reason
  (booted kernel) and the shape phase 7 plans.
- **Test-aware mutant generation** (arXiv 2609.35841, Sep 2026): a model shown the tests writes a wrong copy that passes
  them and is really wrong in 79 to 88 % of cases; rule-made copies 4 to 6 %. The other way round is the tool for the
  weak pile: show a model the surviving damaged copy and ask for the input that tells it from the original.
- **LLMs for equivalent mutant detection** (arXiv 2607.00511, Jul 2026): models are better than older methods at saying
  "this damaged copy is harmless", but it stays an opinion. Here it may only sort the pile, never turn weak into verified.

## The tree

```
Is "verified" worth its name?                                   (28,375)
├─ 1a known-wrong controls, a published catch rate (6.7a)       no model, about a day            (R) first
├─ 1b merge header functions stored twice (A-REP2, decided)     no model; counts drop by about 640  (R) with 1a
├─ 1c watch the Rust for memory errors while it runs            new, from 2612.35176
│     ├─ trial on 300 verified, then decide                     no model, hours                  (R)
│     ├─ all 28,375 at once                                     no model, about a night
│     └─ not now
└─ 1d run them inside a booted kernel (phase 5, step 6.6a)      finds what isolation cannot (ENCRUST)
      ├─ 50 functions with recorded real arguments first        no model                         (R) after 1a-1c
      └─ the whole of phase 5 now

What does the weak pile need?                                   (4,124; 4,106 "tests reject too few copies")
├─ 2a a model writes the input that tells the surviving copy apart   Haiku with the facts, 1 call each
│     ├─ trial on 200, measure how many become verified         about 200 calls                  (R)
│     └─ all 4,106                                              about 4,100 calls
├─ 2b more fuzzing aimed at untested code (6.2, 6.3)            no model, slow, the "rock"
└─ 2c a model says which surviving copies are harmless          sorts the pile only, proves nothing

What does the set-aside pile need?                              (2,692)
├─ 3a 1,581 "the C runs cleanly on no input at all"
│     ├─ record real arguments in a booted kernel and replay    same work as 1d                  (R)
│     ├─ build richer kernel objects around them by hand        engine work per kind, open ended
│     └─ leave them, say so
├─ 3b 530 "runs cleanly on under half the inputs"               look at 30 first: one cause or many?   (R)
└─ 3c small exact gaps: 124 undeclared symbol, 81 variadic, 42 do not compile, 39 struct by value, 34 do not link
      └─ by value and undeclared symbols first (163)            engine work, no model            (R)

The last five                                                    (3 exhausted, 2 parked)
├─ 4a `rdseed_long`, `native_save_fl`: the C is not a steady judge; set aside in the free step (A-OR1)   (R) just do
├─ 4b `do_vmi_align_munmap`: a model writes what exactly went wrong (A6-D, decided)                      (R) just do
└─ 4c the two parked: find why the C program loses inputs                                                 (R) just do

Publishing
├─ release 0.6.0 and new REPRODUCE numbers after 1a-1c          the numbers then carry a tested check   (R)
└─ release now
```

Not on the tree because nothing is to decide: closing backlog rows of phases 3 and 4 that later work overtook (each
checked against today's state, with its evidence), the unexplained three codeless answers, phase 7 (waits for the
owner's reading of `PHASE7.md`), the multi-processor corpus (waits for 1d).

## The owner's choices (29 December 2026, through the decision window)

| Fork | Chosen | In the backlog as |
|---|---|---|
| Where first | Test the checker: 1a controls and catch rate, 1b merge the doubles, then weak, then set aside | A-CHK1, A-REP2 |
| Weak pile | 2a, Haiku writes the telling input, trial on 200, measure, then decide on all | A-WKIN1 |
| 1,581 that run on no input | 3a record real inputs in a booted kernel; "but also build richer kernel objects at the same time, seems helpful, dont if its not": richer objects only where the look at the reasons shows one cause that covers many | A-REAL1, A-WORLD2 |
| Memory errors in the Rust | 1c trial on 300 verified, then decide | A-MEM1 |
| Publishing | After the checker is tested | A-REL6 |

Order of work: A-CHK1, A-REP2, A-MEM1, A-OR1 and the last five, A-WKIN1, A-REAL1 with A-WORLD2, A-REL6.

# 30 December 2026: the owner's idea for the functions still without an input (A-IDEA1)

The idea, in the owner's words: "add logging and follow all functions and command inputs in the c version to build the
database and show it to the ai making the decisions on said inputs, requires a pre analysis run just for this".
It is about the part of the set-aside pile that 0.6.6 does not reach: 211 of 316 sampled (about two thirds), mostly
page-table walkers and functions that follow pointers handed back by other files.

## What is already built of it, and what each part measured

| Part of the idea | Built as | Measured |
|---|---|---|
| Logging the C while it really runs | the recorder (A-REAL1): the lab kernel boots in QEMU, stops at a function, the arguments and the objects behind them are written down (2,987 functions called by the workload, 503 of them set aside) | recordings alone gave 99 of 451 set-aside functions a test; replayed in a process the C runs cleanly on its own recording for 154 of 336 |
| The database, read from the code | the fact cards (A-FACT1, the owner's design, branch `facts-cards`): per function may it sleep, locks, every return value, what it depends on, with file and line | 35,117 cards in 155 s, no model; 1,122 say "cannot run in a process" (addresses, page tables, hardware) |
| Showing it to the one who makes inputs | stand-ins that answer only what the card allows (A-FACT2) | 0 of 30 set-aside functions got a test, 0 of the 14 that call something with a rule; on verified results the tests said less (distinct answers 8,307 -> 6,826) |
| A model decides on inputs | Haiku names telling values (A-WKIN1); Haiku writes whole inputs (A-WKIN2, tool kept, not run on all) | A-WKIN1: 0 of 189 surviving damaged copies told on 40 weak results, same as without it |
| Showing it to the translator | the card and the cleanup functions in the request (A-FACT4) | the text is there; 25 of 61 accounts of wrong translations name exactly that code; that translators now get it right is not measured |

## Reading: for and against

For: the pre-analysis run is cheap and exists twice over (recorder, cards), and the database is worth having for the
translator: a quarter to a half of the known wrong translations are about facts the request did not show.

Against, for the 211: what stops them is not a lack of knowledge about inputs. 197 of the 211 call nothing a card has
a rule for; the test cannot build the object (a page table, a pointer that only another file can hand out), and a
kernel address cannot be put at the same place in a test process. Three trials that gave a generator or a model more
knowledge about inputs moved nothing (A-WKIN1, A-FACT2 twice). More logging of the same kind makes a better
description of an object the test still cannot hold.

So: the idea is right about where the truth is (in the running C), and wrong about where to use it (in a process).
The stronger form keeps the logging and moves the judge to where the objects are.

## The tree

```
The 211 kind: no input can be built in a process           (about 1,780 of the pile by the sample)
├─ 5a judge inside the booted lab kernel                    the idea made stronger; step 6.6a / fork 1d of 29 Dec
│     the recorder stops at a real call, QEMU keeps a snapshot; the C runs to its return, result and changed
│     memory are written down; the snapshot is put back, the Rust (loaded as a module) runs from the same state;
│     the two are compared. Page tables, other files' pointers and hardware state are simply there.
│     ├─ trial on 30 of the 211 that the workload calls     no model for the C side; Rust needs translating (Haiku first)
│     │     measure: how many give a repeatable comparison, seconds per input, how many inputs per function   (R)
│     ├─ build it for all at once                           weeks of engine work before the first number
│     └─ not now
├─ 5b the idea as written: database to a model that writes inputs
│     ├─ trial on 30 of the 211 with cards + recordings in the request, Haiku writes the input (A-WKIN2's tool)
│     │     about 30 calls; three relatives of this trial moved nothing
│     └─ not now                                            (R): measured three times, cause is elsewhere
├─ 5c more recording, same judge                            a longer workload (more of the 2,666 get called at all:
│     today 503), deeper objects (pointers followed further than the contract names)
│     ├─ widen the workload first, count how many more get a test                     no model   (R) with 5a
│     └─ not now
└─ 5d leave them, say so                                    mark them "needs a booted kernel" from the card
      (1,122 cards say it already), publish with the count

The database for the translator                             (the owner's fact cards, branch facts-cards, 0.6.7)
├─ 6a run the handoff on the lab when the run is idle       merge, tests, build, stats, trial 30, tests 200, lint   (R) just do
├─ 6b Haiku trial of the fuller request                     one first answer each for the functions of the 61 accounts,
│     with the request of 0.6.6 and of 0.6.7                about 2 x 25 to 61 calls; the handoff leaves it to the owner   (R)
└─ 6c a run under 0.6.7                                     the whole set-aside pile and the exhausted go again; after 6a, 6b

`rdseed_long` (the owner's question: "isnt that what a seed does")
├─ 7a stand in for the instruction                          RDSEED becomes a recorded call that the test answers, as
│     wrmsr already is: the C and the Rust then get the same "random" number and can be compared   (R)
└─ 7b leave it weak with its reason                         as it is since 0.6.2
```

## The owner's choices (30 December 2026, 18:40, through the decision window)

| Fork | Chosen | In the backlog as |
|---|---|---|
| The functions no test process can hold | 5a: judge inside the booted lab kernel, trial on 30 of the 211, with a longer workload (5c) | A-VM1 |
| The fact cards | 6a: merge when the run is idle and do the handoff's steps; hold the run with an `anvil pause` and its reason so that no restart begins a 0.6.7 run before the owner says so | A-FACT5 |
| Haiku trial of the fuller request | 6b: yes, run it | A-FACT6 |
| Checker, reads past the end of an object | adopt `-fmax-type-align=1` with the next version, so everything is made again once | A-MEM2 |
| Checker, second compilation of the C | as a report only, never a refusal. Owner: "something changing between compiles, something getting not desired i bet sus what goes in and out of that data point" | A-MEM3 |
| `rdseed_long` | 7a: the test stands in for the instruction | A-OR1 |
