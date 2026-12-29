# A-CPU28: two cores stay the owner's, Anvil works on the other 28 threads (29 December 2026)

Machine: Ryzen 9 9950X3D, 16 cores, 32 threads (thread N and N+16 share a core), 60 GiB.
Owner's cores: 0 and 1 with their second threads = processors 0, 1, 16, 17. Work processors: 2-15, 18-31.

## Same checker work with 6 and with 28 helper processes

`measure.sh JOBS NAME`: `anvil controls --planted 100` (184 known-wrong translations judged again; reads the store,
changes nothing), in turn 6, 28, 6, 28, while the Fedora package compile of another task was paused. Rows: `result.jsonl`.

| helpers | seconds | peak memory of the scope | ran on processors 0, 1, 16 or 17 |
|---|---|---|---|
| 6 | 174.2 | 3,193 MiB | never |
| 28 | 134.2 | 9,421 MiB | never |
| 6 | 157.6 | 3,397 MiB | never |
| 28 | 127.7 | 9,386 MiB | never |

The batch is small: its time is set by its few slowest functions, so it says little about the rate of a long run
(1.27 times faster here). It does say that 28 helpers stay under the 16 GiB "slow down" limit of the scope (9.4 GiB),
so the limits 16 / 24 GiB stay as they are. Verdicts were the same in three of the four runs; the first judged one
planted fault differently (49 refused and 12 accepted, the others 50 and 11): that swing was known before this change.

## The real run

Until 18:40 the run of the day worked with 8 workers (`out/anvil/config.json` said 8) on any processor:
18:21:09 (resumed) to 18:40:30, 1,188 functions judged = about 3,700 an hour.
Restarted 18:41:28 with the new launcher (28 workers, scope `anvil-run-2789697`, processors 2-15,18-31):
18:41:50 to 18:48:03, 785 functions judged = about 7,600 an hour (2.05 times), peak memory 6.6 GiB in the first minutes.
Both figures were taken while a package compile of another task used the same 28 threads, so neither is the rate
of an undisturbed machine. In five looks one second apart every thread of the scope was on a work processor.
