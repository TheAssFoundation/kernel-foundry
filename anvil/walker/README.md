# The line walker, as Anvil runs it

The owner's idea and first code (handoff of 31 December 2026, `evidence/anvil-walk/`, kept there as it was sent):
run the C on nothing, one line at a time, write down what each line reads, writes, compares and calls, then set what
a line looked at to something else until every line ran.

These are the same programs, run by `anvil/walked.py` as a separate process for the tier `+walked`:
`push.py` (walk), `report.py`, `feed.py` (report to contract and inputs), `export.py` (writes `walked.json`).
Changed against the handoff: batches end at the time limit and settings that never end take their turn last
(`push.py`); the report names the user's memory (`report.py`); the contract carries `walked` for the driver
(`feed.py`: registers, user memory that faults, fixed addresses).

Later the same day, found by measuring on 30 set-aside functions: an object an argument points at keeps the fields
and pointers the walk saw (`WALK_ARGS=0`: as the first trial was); a run of the walk on which the C returned is
replayed as an input, four inputs of ten (`WALK_REPLAY=0` off); a read before an object (a negative offset) is not
a field of it; an input's last eight bytes say which user accesses fault.

Environment: WALK_KEY, WALK_CORPUS, WALK_OBJ, WALK_OUT, WALK_SECONDS (400), WALK_PROCS (3), WALK_GAPS (abc).
Written with AI assistance (Claude).
