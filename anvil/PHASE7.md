# Anvil phase 7: the safe pass

Ordered by the owner on 28 December 2026. Written for Anvil 0.5.5, Linux 7.3.8, x86-64. A plan; nothing of it is built yet
except the first count.

## Goal

Today every verified translation is one `unsafe` function: the compiler checks nothing inside it that C would not also let
through. The safe pass moves the code that needs no such licence under `#![forbid(unsafe_code)]` and leaves a small, named,
reviewed rest. **Target: about 15% trusted code, 85% under `forbid(unsafe_code)`.**

**The original C stays the judge at every step.** A rewrite is accepted only if it passes everything the translation it
replaces passed (same inputs, hidden inputs, damaged copies), and from step 7.2 on also the boots of phase 5.

## Where it starts (first count, 28 December 2026)

`evidence/anvil-safe/count.py` on the 28,178 verified records (1,042,084 lines; records, not distinct functions). A count by
pattern, not by the compiler: good for sizes, not for a claim about one function.

| | |
|---|---:|
| Functions declared unsafe as a whole | 28,178 of 28,178 |
| Separate `unsafe { }` blocks | 68 |
| Functions with a raw pointer parameter | 21,719 (31,076 parameters) |
| Raw dereferences | about 89,000 |

Why a function needs it (more than one reason can apply):

| Reason | Functions it applies to | Functions where it is the only reason | Their lines |
|---|---:|---:|---:|
| Pointer from C (a raw pointer parameter) | 21,719 | 10,469 | 221,697 |
| Calls kernel C | 10,806 | 380 | 6,728 |
| Shared state (kernel variables) | 9,572 | 9 | 274 |
| Hardware (inline assembly) | 2,204 | 156 | 4,122 |
| Several reasons at once | | 13,398 | 777,802 |
| **Not needed** (none of the above) | 3,766 | 3,766 | 31,461 |

So today 0% is under `forbid`, 3% could be there almost for free, and three quarters of the lines sit in functions with
several reasons at once: the target is reached in the later steps, not the first.

## Steps

| Step | What | Done when | Model calls |
|---|---|---|---|
| 7.0 Exact count | Let the compiler count: build each translation with the lint that names every unsafe operation inside an unsafe function (`unsafe_op_in_unsafe_fn`) and sort the operations by kind (raw dereference, call of an unsafe function, access to a mutable static, assembly). Per function and in total; in the reference index | Every verified function has its list; the pattern count above is replaced by it; the share of trusted lines is one reproducible number | none |
| 7.1a Not needed | The 3,766: drop `unsafe`, build under `forbid(unsafe_code)`. Where the object code is the same program as before, nothing more is needed; otherwise the C judges it again | Counted: how many build, how many are the same program, how many the C had to judge | none |
| 7.1b Inside one function | Split each remaining function in two: a thin shell that turns what C hands over into checked Rust values once, at the top (a pointer and its length become a slice; the lengths are already in the function's contract), and a body under `forbid(unsafe_code)`. A model writes it, up the same ladder; the C judges | Trusted share after the step, by reason; every rewrite passed the full check; functions where it did not work keep their old translation and say why | one or more per function: a trial of 200 first, then the owner decides |
| 7.2 Files and structs together | One Rust type per kernel struct, laid out by the compiler and checked against the C's offsets at build time, instead of byte offsets in every function. The functions of one C file become one module; calls between converted functions become ordinary safe calls | A file counts when all its converted functions pass the check together and its kernel boots (phase 5, the multi-processor kernel included) | a trial of 5 files first |
| 7.3 Subsystems | Shared state behind safe types (a lock gives a guard, the guard gives the data); hardware access in one small trusted module per subsystem; everything else `forbid(unsafe_code)` | Per subsystem: trusted share, boots, and stress on several processors | set with the owner per subsystem |

Order: 7.0 and 7.1a need no model and can start at once. 7.1b waits for phase 6 steps 6.2 to 6.4, so that no wrong or
weakly tested translation is polished. 7.2 and 7.3 need phase 5 and the multi-processor kernel (`lab-smp`).

## What can go wrong, and the rule for it

- **A Rust reference promises more than a C pointer.** `&mut T` says nobody else touches the data; C never promised that.
  Turning a pointer into a reference is done only where the function's contract shows it holds (a buffer nobody else is
  given); otherwise the shell keeps a raw pointer or a cell. A test cannot see this fault, so it is a rule, written down
  per shell, and part of the trusted share.
- **Safe does not mean right.** `forbid(unsafe_code)` rules out memory faults, not wrong answers. The C's verdict counts
  the same before and after.
- **A panic is not a kernel error path.** Safe Rust checks bounds and can panic where C returned garbage or an error.
  Every rewrite records whether it can panic (the checker already notes `can_panic`); a function that could not before
  must not be able to after.
- **The number is not the goal.** A step that raises the share by hiding unsafe code behind a helper does not count: the
  trusted share is measured over everything that is not under `forbid`, helpers included.

## Not in this phase

Nothing installs a kernel. No verdict changes without the C. No claim of soundness beyond what was checked and what the
written rules cover.
