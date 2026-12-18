# Foundry Lab

[Shared handoff](../SESSION.md) · [Operator guide](cycle/README.md) · [Test report](cycle/test-report.txt)

Cycle connects a research question to a bounded implementation, a build check and a recorded outcome. Codex and Claude alternate. The owner can pause the lab or stop after a turn. The dashboard records whether Unreal triggered a pause. A paused controller takes MCP offline intentionally.

## Cycle 1.2

Ledger #78 reached the build and stopped at the BBP diagnostic export check. Three fixed-bound loops remove the extra generic exports seen at size optimization. The controller still checks the exact symbol set, Rust flags, configuration, object receipts and linked bytes. A real kernel build remains outstanding.

The controller checks resources before a model call and again before building. On failure it distinguishes temporary shortages from a repeat of the same failed build. The owner can authorize one retry or set aside a specific stale result after verification. [The operator guide](cycle/README.md) covers these controls and the optional `RESEARCH.md` brief. The [long-run recall design](research/turn-memory.md) is deferred.

## Cycle 1.1 history

The controller now saves the verified selection before stopping for a Documents conflict. On Start it checks for an interrupted record and either reconciles it or names the row that needs inspection. The public recovery test runs without an account, private ledger, VM or model call. It includes a damaged outcome and a second Start to check that recovery is idempotent.

This update keeps the dashboard ticket and manual resume behavior. A controller restart invalidates the old tab. Reopen the application from the menu.

## Rebuild and check the upgrade

From a clean checkout, with Python 3 and Node installed, run the following in the repository root.

```sh
cd foundry-lab
python3 -B verify.py
python3 -B cycle/tests/offline.py
node cycle/tests/panel.js cycle/stage/*/*/assets/index.html
```

This builds `Foundry-Cycle.zip` and checks the published snapshot, archive census, baseline configuration, TRACTOR inventory, controller logic and four dashboard variants. The test report gives the scope of other tests that used private fixtures or archived kernel images. Full installation requires the existing owner deployment. The public build neither starts the lab nor submits a turn.

With an x86-64 Rust compiler, gcc and binutils, run `python3 -B cycle/tests/exports.py` as well. This checks host objects at size optimization and compares BBP output with an independent formula. The kernel build still has to pass with its own target and core.

## Source map

| Question | Start here |
| --- | --- |
| What runs during a turn? | [Cycle logic](cycle/src/cycle.py), [assembled controller](current/src/controller.py) and [turn packet](current/src/turn_packet.py) |
| How is an interrupted turn checked? | [Reconciliation](cycle/src/reconcile.py), [retry checks](cycle/src/retry_guard.py) and [recovery fixture](cycle/tests/recovery.py) |
| What reaches the next agent? | [Handoff comparison](cycle/src/handoff.py), [packet builder](cycle/src/turn_packet.py) and [review tests](cycle/tests/review.py) |
| Which changes are permitted? | [Edit rules](cycle/src/edit_rules.py), [build worker](cycle/src/forge_build.py) and [pilot recipes](cycle/pilot/) |
| What do the buttons do? | [Panel](cycle/panel.js) and [assembled dashboard](current/assets/index.html) |
| How does the upgrade fit together? | [Packer](cycle/pack.py), [integration](cycle/integrate.py) and [installer](cycle/installer.py) |
| Where are the original controls? | [Base controller](ForgeLab/src/), [guest](ForgeLab/guest/), [proof records](ForgeLab/proof/) and [ledger tools](testing/tools/) |
| Where can I check the evidence? | [7.3.8 diagnostic excerpts](research/7.3.8/), [TRACTOR inventory](research/tractor/KFT-TRACTOR-Plan.md) and [benchmark plan](research/final-benchmark.md) |

Edit the maintained sources under `cycle/`. The `current/` directory is a review snapshot of the assembled post-maintenance variant. The packer also uses `ForgeLab/`, `kf-turns/` and `lab-maint/` for historical inputs. Preserve their bytes. The packer uses the old integration functions and the frozen Cycle 1 and 1.1 sources to reconstruct pinned rollback files. The maintained relay and packet live in `cycle/src/`. The older setup helper is retained for provenance. Run the Cycle installer only on a supported deployment.

Public evidence includes selected diagnostic records and reproducible inputs. It excludes the live ledger, account information, model transcripts, owner-specific configuration, VM disks and kernel images. Check every new result against its actual build identity. A diagnostic pass cannot release a kernel.
