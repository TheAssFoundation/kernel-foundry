# HANDOFF: walk the C line by line to find its inputs

For the agent working on kernel-foundry / Anvil. Tried on 0.7.1 (`5a3b994`) and again on 0.7.2 (`74427a3`).
Code: `anvil-walk.patch`, adds only `evidence/anvil-walk/`. No file of Anvil is changed.

## The idea (owner's)

Do not guess what a function needs and do not look it up. Run the C on nothing, one line at a time, and write down what
each line reads, writes, compares, calls, and where each pointer goes. That log is the manual. Then set whatever a line
looked at to something else, until every line has run.

## What was tried

One function, drawn by lottery from the set-aside ones in the 30-function trial:
`arch/x86/kernel/fpu/signal.c::copy_fpstate_to_sigframe`.

| | inputs that count | places in the C the test runs |
|---|---|---|
| 0.7.1 as it is (19 contracts) | 0 % | 0 of 41 |
| 0.7.2 with the facts of the upgraded Smatch (your `trial-30-facts.txt`) | 0 % | 0 of 41 |
| walker's objects, Anvil's own values | 41 % (still set aside) | |
| walker's objects and values | 62 to 66 % (four runs) | 33 or 34 of 41 |

- The walk alone ran all 41 places of the C, in about 155 s on 2 cores. Three more places exist that no instruction leads to.
- A Rust translation passes the unchanged `check.check` on both versions.
- Of every mistake `mutants_of` can plant, 64 of 82 are caught (78 %). The usual draw of 8 catches 4, so Anvil itself
  would file this one as weak.
- Why Anvil could not do it: `x86_task_fpu()` is the memory directly BEHIND `task_struct`, and a pointer sits there at
  0x810. Anvil's object ends at 0x800. `+room` puts plain bytes there, not a pointer. No list of values fixes that.
  The walker saw it on its first run.

## Two more functions, to see if it is a one-off

- `kernel/kallsyms.c::get_symbol_pos`: 19 of 20 places in 7 s, report correct. Feeding it to Anvil still gives 0 %, see gap 3.
- `mm/page_alloc.c::change_pageblock_range`: 16 of 22 places in 12 s, then its long loops ate the time limit. Not solved.

So on three functions: the walk ran everything on one, nearly everything on the second, and stalled on the third. The step
from report to Anvil worked on one of two. That is all that is proven.

## Run it

```
git apply anvil-walk.patch
WALK_KEY='arch/x86/kernel/fpu/signal.c::copy_fpstate_to_sigframe' \
WALK_CORPUS=out/anvil/corpus/lab WALK_OBJ=out/anvil/objcache WALK_OUT=/tmp/walk/one \
sh evidence/anvil-walk/run.sh
```

`WALK_SECONDS` limits the walk (400). The whole run takes about 4 minutes on 2 cores.
Compare with `example-report.txt`, `example-run.txt`, `example-planted.txt`.

| file | does |
|---|---|
| `harness.c` | runs the C; first touch of any address is caught, logged, then given memory. Every fresh word is a number of its own that is also the address of a new empty object, so followed pointers build objects by themselves |
| `walk.py`, `see.py` | builds it; shows one run line by line |
| `push.py` | changes what the lines looked at until every place ran |
| `dead.py` | places no instruction leads to, so nobody hunts them |
| `report.py` | the report: objects, offsets, sizes, what decides, calls, faults, ends |
| `feed.py` | report to contract and inputs, handed to `oracle._vote(given=...)` |
| `cover.py` | which places the resulting test runs |

## Build this, in this order

1. **Three gaps in the driver.** They stop good inputs from counting, whoever finds them.
   1. *User memory that faults.* Only `get_user`/`put_user` calls are recovered. A fault in `__clear_user`, `copy_to_user`
      or XSAVE kills the run. Every inline fault site has an `__ex_table` entry: `recover()` in `harness.c` follows it.
      Let an input say "the n-th user access faults". Missing here: clearing the frame after a failed save, the retry, and its `return false`.
   2. *CPU registers are an input.* FXSAVE/XSAVE store whatever the registers hold, so the two C builds differ. All
      513 inputs struck in the last run were struck for this: every FXSAVE run and the XSAVE runs that save vector
      registers. None crashed, and every XSAVE run without them counts. Set the x87 and vector registers to a fixed pattern right before the call.
   3. *Kernel variables sit at different addresses in the two C builds.* A function that computes with the address of a
      table (`get_symbol_pos`, all relative pointers) can never agree. Give them the same address in every build, Rust included.
2. **A new tier `+walked`**, tried only when everything else gave no input. Object sizes, pointers inside objects, and one
   pointer to the middle of another object (`fpu_fpregs_owner_ctx` = task + 0x800; today only possible as a plain number).
3. **Loops in the walk.** Stop a batch at the time limit, and give long-running settings a lower turn.
4. **Then measure on the same 30 functions**, 18 of which fail with "no input contract". Report how many get a test, before and after.

## Rules that stay

- The original C is the only judge. The walker finds inputs, it never decides a verdict.
- It only ADDS inputs. Never drop or narrow what Anvil already tries.
- Judge and planted mistakes run unchanged.

## Done when

- [ ] `run.sh` on the function above gives an oracle, and the example translation passes
- [ ] each of the three gaps has a control that fails before and passes after
- [ ] the full suites give the same results as before for functions that already had a test
- [ ] the 30-function table exists, with the failures named

Written with AI assistance (Claude).
