# HANDOFF: why the 12 leftovers fail, and fixes for most of it

For the agent working on kernel-foundry / Anvil. Made against 0.7.4 (`1f8c0c4`).
Code: `anvil-walker-fixes.patch`, four files: `anvil/worlddrv.py`, `anvil/walker/harness.c`, `push.py`, `feed.py`.

## The pattern

The table reads like "no right test exists". For most of the twelve that is not so: a tool broke before the function got
a fair try. Several of the reasons in the table were guesses and are wrong.

| cause | functions | in the table as |
|---|---|---|
| The driver writes into a read-only table | `check_conflict`, `__change_page_attr` | "not looked into", "page tables are the guess" |
| The walker died on `cli` | `perf_remove_from_context`, `__free_pages_ok` | "a pointer taken from the event is NULL" |
| The walker could not follow a call through a pointer | `pick_next_task`, `runtime_const_fixup`, `walk_pud_range` | "never found an end", "walk->ops NULL" |
| `feed.py` dropped every function pointer and made every call that returns an object return NULL | `pick_next_task` and any other | "the task handed back is NULL" |
| Page addresses: no memory map | `topa_insert_pages`, `__free_pages_ok`, `change_pageblock_range`, `init_pageblock_migratetype`, `walk_pud_range` | the same, correct |
| Replayed runs put 0 where the walk had read something else | every walked function | not seen |

## Result, same yardstick as the table

| function | before | after | inputs that count |
|---|---|---|---|
| `check_conflict` | set aside | test, plain tier `world+calm`, no walk needed | 1,467 of 1,500 |
| `init_pageblock_migratetype` | set aside | test (the walk) | 1,500 of 1,500 |
| `change_pageblock_range` | set aside | test (the walk) | 1,038 of 1,500 |
| `do_notify_parent_cldstop` | set aside | test (the walk) | 1,038 of 1,500, of them 507 end in BUG() |
| `__free_pages_ok` | set aside | test (the walk) | 895 of 1,500 |

Each came out as a test in every run after its fix (three to five runs). `get_symbol_pos` and `enqueue_entity` still have theirs.
No Rust was judged with these tests yet. `check_conflict` only prints, so its test tells little: one distinct answer.
`copy_fpstate_to_sigframe` could not be checked here: it does not link on this machine, with or without the patch. Rerun it.

Suites run here, patched and untouched side by side: walked, world, real, room, thin, check, vary, written, solve, doubles,
engine, smatch give the same results. One failure in both, the `copy_fpstate_to_sigframe` link problem above. `test_pipeline`
and `same_drivers.py` were not run here.

## What the patch does

1. **Read-only tables** (`worlddrv.py`, `RDONLY`). `static const char *lvltxt[]` is never written, so the compiler puts it
   into read-only memory even without `const` on the array. The driver filled it and crashed before calling the C. Now
   such a variable keeps its own contents. This concerns EVERY tier, not only the walk: functions set aside earlier with
   "best 0 %" and "the C stops (!sig 11)" are worth a rerun.
   Only drivers with a variable of the unit itself change their text.
2. **The walker** (`harness.c`). `cli`, `sti`, `hlt`, `rdmsr`, `wrmsr` are logged and stepped over. A call through a
   pointer into an object is logged as `@object.offset` and answered like any outside call. `ret NAME N new` answers with a
   fresh object. Killed runs and full tables end cleanly.
3. **A memory map** (`harness.c`, `feed.py`, `WALKED_AT`). Objects lie where the kernel's own sums expect them:
   `vmemmap_base` = 0x400000000000, `page_offset_base` = 0x500000000000, so page to number to address leads to the right
   object. The test puts every object at a fixed address with the same relation. New settings: `@virt` (address of a
   page's memory), `@pte FLAGS` (a table entry leading to it), `arg N mem`. The map is a fact, the search may not change it.
4. **The hand-over** (`feed.py`). Function pointers and returned objects come from Anvil's own contract. A run on which the
   C returned is replayed with the values its lines read, and with its answers. At most 220 objects go into the
   report (the driver stops at 512 zones, exit 97).

## Still set aside, with the reason that was seen

- `runtime_const_fixup`: the walk now runs 4 of 4 places. Anvil's contract has `start` and `end` as two separate buffers;
  the function needs `end` to point into the object of `start`. Contract work, small.
- `pick_next_task`: loops over the scheduler classes between two linker symbols; `sched_class` must be one of the real ones.
- `topa_insert_pages`: 23 of 29 places, 40 runs return. One slot (`data_pages[0]`) holds an object in some runs and a page's
  memory in others, the contract can only say one. A first try at that made `init_pageblock_migratetype` worse and was taken out.
- `perf_remove_from_context`: 1 to about 40 of 347 places; 645 of 1,500 inputs run in both builds. Waits in a loop for another CPU's answer.
- `__change_page_attr`: ran 742 of 1,500 inputs in one run (750 are needed), far fewer in others. Not stable.
- `walk_pud_range`: by hand (`set arg0 0 8 @pte 67`, `set mem:arg0.0 0 8 @pte 67`) it goes two tables deep. The search spends its
  time on runs that never end.
- `__objpool_try_get_slot`: 7 of 10 places; most inputs spin. Not worked on.

## Order

1. Apply, run the suites and `same_drivers.py`.
2. A control for each of the four parts that fails before and passes after.
3. Rerun ALL functions set aside with "no input contract", not only the 30: parts 1 and 2 are general.
4. Report for each what stops it, taken from the crash (debugger or `see.py`), never a guess. "Not looked into" is a fine answer.

## Rules that stay

The original C is the only judge. The walk only adds inputs. Judge and planted mistakes stay as they are.

Written with AI assistance (Claude).
