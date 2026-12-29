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
