# Anvil weak-results kit

For Anvil 0.5.1 (`TheAssFoundation/kernel-foundry`, branch `research`, commit `ad224a8`). Made on 26 December 2026 in a workspace outside the lab. Nothing here was run in the lab.

**Read `Anvil_Weak_Results_Handoff.md` first.** It has the findings, the evidence and a suggested order of work.

| File | What it is |
|---|---|
| `Anvil_Weak_Results_Handoff.md` | What was found and how it was checked |
| `0001-world-a-word-of-0-is-not-a-word-of-1.patch` | One commit on `ad224a8`, for `git am` on a branch. Fixes the comparison of memory in functions with a world and adds a test. After applying: `anvil recheck --rebuild`, never a plain recheck (handoff, section 2) |
| `weak_look.py` | Why a result is weak: every damaged copy, its fate, and whether the inputs get to the damage. `--sample N` for a summary, `--rejected` to look at the rejected copies too |
| `test_weak_look.py` | 30 tests of where `weak_look.py` puts its traps. Needs only rustc |
| `weak_breakdown.py` | Counts from a state folder. Sections 2d and 2e are new |
| `evidence-0.5.1/` | Raw output of this run, the lists of functions used, and the small scripts that made them |
| `2026-12-24-anvil-0.2.0/` | The kit of 24 December (checker patches, probes, evidence). Already applied upstream as `21d7ee5..86b4f67`; kept for the record |

The tools open the database read-only, compile in a temporary folder and write nothing into `out/anvil`. Run them from the repository root:

```sh
python3 -B /path/to/kit/weak_breakdown.py
python3 -B /path/to/kit/weak_look.py --sample 60 --newest --jobs 8 --json /tmp/weak-look.json
python3 -B /path/to/kit/weak_look.py KEY_OR_PART --all
python3 -B /path/to/kit/weak_look.py --sample 300 --states verified --rejected --jobs 8
python3 -B /path/to/kit/test_weak_look.py
```

`weak_look.py` judges each function again, so it uses the processor. Run it while the engine is idle, or with `--jobs 2`.

## `evidence-0.5.1/`

| File | From |
|---|---|
| `suites-clang20.log`, `suites-clang18.log` | Anvil's six test suites on `ad224a8` |
| `suites-with-the-patch.log` | the same with the patch applied |
| `kit-doctor-corpus.log` | `kit.py doctor` and `kit.py corpus` in this workspace |
| `judge-official-300.log` | `kit.py judge kit/sample-300.txt replay` after the replay |
| `sample-limit-40.txt` | 40 archived results at the limit, drawn with `tools/archive_stats.py` data and seed 20261226 |
| `look-limit.json`, `look-limit.txt` | `weak_look.py --sample 40 --states verified,weak --keys sample-limit-40.txt --rejected` |
| `look-weak.json`, `look-weak.txt` | `weak_look.py --sample 10 --states weak --rejected` |
| `planted-0-for-1.txt` | `tools/cmos_probe.py` on `ad224a8` and with the patch |
| `planted-through-the-engine.txt` | the archived translation with one planted error, sent through the engine of `ad224a8`: ends verified |
| `recheck-after-the-patch.txt` | plain recheck against `--rebuild` on three functions |
| `fixed-replay.txt` | `tools/compare_fix.py`: the same stored translations under both checkers |
| `tools/` | the scripts, with the paths of the workspace they ran in |
