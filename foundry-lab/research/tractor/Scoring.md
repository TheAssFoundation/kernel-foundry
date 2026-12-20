# Scoring TRACTOR B02 results in Foundry

[The comparison plan](KFT-TRACTOR-Plan.md) separates a staged conversion from a direct translation. Keep one run ID per route, input revision, attempt and toolchain. Retain the actual raw output for each run. The [independent scorer](score.py) consumes **already adjudicated verdicts**. It does not run a translator, determine C semantics or verify what a runner observed.

Start with the two-case pilot. Use the [public corpus at the inventory revision](https://github.com/DARPA-TRACTOR-Program/PUBLIC-Test-Corpus/tree/37960ee08a7c644ee66e29855eca33903f702e67). Normalize each eligible result as a JSON object on a separate line. A record has exactly four string fields.

| Field | Required value |
| --- | --- |
| run | Same nonempty ID on every row |
| path | Exact public input path in B02-vectors.csv |
| git_blob_oid | Git object ID for the input bytes used, matching the inventory |
| verdict | One of pass, mismatch, compile_error, run_error, missing_output |

A compile failure affects every eligible input for that case. Emit a compile_error row for each. An absent output from an attempted comparison gets missing_output. A missing record invalidates the run. Exclude only the inventory entries marked excluded_ub. Keep first and repaired attempts separate. Supplemental ownership, static linkage and safety checks stay separate from the public result.

Run from foundry-lab with Python 3.11 or later.

    python3 -B research/tractor/score.py pilot run.jsonl
    python3 -B research/tractor/score.py full run.jsonl
    python3 -B research/tractor/test_score.py

Exit 0 means every submitted eligible verdict passed and all expected entries are present. Exit 1 means a complete report with discrepancies. Exit 2 means invalid or incomplete input. The last command tests the reducer with synthetic verdicts.

The pilot expects 170 tu_linkage inputs and 10 lines_in_buffer_lib inputs. The full inventory contains 1,386 inputs. It excludes 99 and scores 1,287 across 83 eligible cases. Three whole cases remain unscored. A case passes only when every eligible input passes. Order has no effect. Compare both the case total and the vector total against the runner. Investigate any disagreement before using either number.

This report gives no kernel, boot, review or promotion credit. An offline score cannot settle the kernel ABI, the original linked image, scheduler behavior or memory ordering.
