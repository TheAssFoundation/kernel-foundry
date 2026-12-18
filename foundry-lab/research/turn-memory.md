# Remembering earlier results between turns

Design for review after the first real native pilot passes. This proposal carries no build, qualification or research credit.

## Problem

Cycle 1.1 passed the last analysis, three earlier notes, open cases and selected excerpts to tool-free model processes. Older primary material could be selected again, but older peer reports generally disappeared from the packet after two rows. A repeated question could identify the earlier row while omitting its answer. Cycle 1.2 adds a bounded incident excerpt and one optional owner brief. Neither provides a durable record of conclusions.

## First experiment

1. When the overlap check identifies an earlier question, look for the receipt that actually consumed that row. Match its input ledger hash, verified input journal number and event chain, actor and relevant scope. A neighboring row can be a manual insert, interrupted attempt or unrelated answer.
2. Check the vault digest and original source references. Include a short answer from the verified result and a link to its ledger row as historical context. Preserve whether it reported, disputed or left the question open. Require independent primary evidence for any new claim.
3. If the history is missing, ambiguous, contradicted or bound to a different build, show the gap. Keep the current question intact. The overlap heuristic alone cannot close a case.
4. Replay pinned packets with and without this context, under the same byte limit. Measure correct recoveries, false matches, missed answers, stale-build leakage and displacement of primary sources. Include a changed recipe, a manual intervening row, an interrupted record, two similar CRC questions and a later correction.

## If a longer run shows a need

Derive a bounded list of conclusions from verified turn receipts. Each item should carry one sentence, its scope and evidence pins, current status and the proving row. Only a new recorded turn can add, dispute, supersede or retire a conclusion. Keep earlier rows immutable. Rank relevant items inside the existing packet budget. Prefer a rebuildable view over another permanent copy of the ledger or logs. Test that replay from an empty cache produces the same view and that case, source, config or build changes invalidate stale answers.
