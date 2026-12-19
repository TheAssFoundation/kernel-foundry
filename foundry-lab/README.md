# Foundry Lab

[Shared handoff](../SESSION.md) · [Operator guide](cycle/README.md) · [Test report](cycle/test-report.txt)

Cycle connects a research question to a bounded implementation, a build check and a recorded outcome. Codex and Claude alternate. The owner can pause the lab or stop after a turn. The dashboard records whether Unreal triggered a pause. A paused controller takes MCP offline intentionally.

## Cycle 1.7

Run `bash cycle/upgrade.sh` for a normal update. To [start over with the three original helpers](cycle/README.md#start-again-at-three-helpers), run `bash cycle/upgrade.sh --fresh` once while idle. The reset leaves past evidence intact and clears the active selection, model context, retries and qualification credit. Neither command starts a batch. The pilot is unchanged from 1.6.

Manual and automatic qualifications use the same checks. When the startup line is missing, the [worker](cycle/src/guest_recovery.py) distinguishes lost output from conflicting identities. An isolated recording failure can trigger one extra boot. The failed attempt never earns credit.

## Cycle 1.6 history

[Run the release check and upgrade](cycle/README.md) with `bash cycle/upgrade.sh` from this directory while Foundry is open and idle. The command checks the existing service and rehearses stage 5 in a private, networkless build area before installing. A failure stops the update. It starts no model or guest. The release test can also run on its own after `verify.py` with `bash cycle/tests/kbuild.sh auto full 5`.

[Python](cycle/pilot/audit.py) and an [independent Rust reader](cycle/pilot/foundry_objcheck.rs) must agree on each prelink object and its linked functions. Each emitted instruction must pass the explicit x86-64 instruction list. [The controller](cycle/src/receipt_types.py) checks the structure of saved evidence before selecting a build. This changes the pilot. Preserve prior results, then rebuild the baseline and both CRC stages. See [what has been measured](cycle/test-report.txt). No helper body or qualification rule changed.

## Cycle 1.5 history

A saved failure no longer occupies the guest queue indefinitely. The [worker](cycle/src/guest_recovery.py) checks the journal and saved recording before allowing one fresh boot for a missing Euler result. Failed attempts remain uncredited and inspectable. The controller can continue independent implementation work while qualification stays open.

Use the [one-command setup](cycle/README.md) to update an idle lab or a lab with a saved failed check, merge the four standing rules and enable eligible research on every turn. Existing pauses are preserved. The installer starts no model batch. New build attempts capture the container tool versions early. A post-link reporting error has its own outcome. The [regressions](cycle/tests/round7.py) cover the failure paths. The pilot sources remain identical to 1.3.3.

## Cycle 1.4 history

Both agents receive [standing rules](cycle/src/AGENTS.md), the pilot audit and the controller’s actual link checks on every turn. A maintainer note explains changed pilots after blocked builds, including the evidence for the 1.2 failure. After a link, a [bounded summary](cycle/src/turn_evidence.py) exposes object and function hashes, relocation offsets, toolchain versions and passed checks. Each new automatic row identifies the rules in effect. See [packet scope and file locations](cycle/README.md#what-each-turn-receives).

The 1.3.3 pilot is unchanged. The installer preserves verified selections from that release, older evidence, the owner’s manual guide and the optional research brief. Upgrade while paused. The installer starts no research, compilation or qualification.

## Cycle 1.3.3 history

The Foundry tab keeps the mint cube. A gray dot pulses during a batch or a guest run. Blue marks an unseen result or a hold. Focusing the tab acknowledges the dot and leaves the result and all lab controls alone. Idle shows just the cube. This uses the dashboard’s existing status updates.

A failed image build now reports the first specific compiler or linker error ahead of recursive make summaries. During Rust preparation the console folds repeated bindgen warnings across timestamps and retains a bounded set of recent messages. The compressed receipt still contains every original byte. The controller checks output limits during the build and after the final write.

The instructions now spell out the comment and loop restrictions. All five editable bodies pass the existing rules. Moving the square-root comments and changing the order of two operations in corrected `int_pow` changes the pilot fingerprint. See the [fresh native results](research/7.3.8/cycle-1.3.3.json) and [remaining owner checks](cycle/README.md). Direct upgrades through 1.3.2 preserve old evidence. A new selection needs a fresh owner build.

## Cycle 1.3.2 dashboard

The pinned browser tab uses the same mint cube as the desktop launcher. The dashboard embeds it directly.

Click or tap outside Run history, Turn history, Build details or Evidence to dismiss the window. Escape and the red × also close it. The × stays visible while scrolling. A late log response cannot reopen a dismissed window. Confirmation prompts for lab actions are unchanged.

The 1.3.1 and 1.3.2 dashboard releases kept the 1.3 controller and pilot.

## Cycle 1.3 build changes

The first 1.2 turn reported three warnings. The private log for row #79 stays on the owner’s machine. An independent Linux 7.3.8 build reproduced those visibility warnings and a later audit failure in both Rust arms. With kernel overflow checks, the old square root contained nine calls to panic routines.

Cycle 1.3 keeps overflow checks and the no-call audit. Both math implementations now use a 32-round integer square root and module-scoped helpers. Kbuild compiles the five pilot objects before the first image of each trial. Failed builds report the terminating error, and each agent sees when it can edit a helper.

[Stage 3 results](research/7.3.8/cycle-1.3.json) cover two clean builds of each of the three images and four software-emulated smoke boots. The owner’s Podman build and KVM qualification remain separate. Promotion stays on HOLD.

## Cycle 1.2 history

Ledger #78 reached the build and stopped at the BBP diagnostic export check. Three fixed-bound loops remove the extra generic exports seen at size optimization. The controller still checks the exact symbol set, Rust flags, configuration, object receipts and linked bytes. A full kernel build was still outstanding at that release.

The controller checks resources before a model call and again before building. On failure it distinguishes temporary shortages from a repeat of the same failed build. The owner can authorize one retry or set aside a specific stale result after verification. [The operator guide](cycle/README.md) covers these controls and the optional `RESEARCH.md` brief. The [long-run recall design](research/turn-memory.md) is deferred.

## Cycle 1.1 history

The controller now saves the verified selection before stopping for a Documents conflict. On Start it checks for an interrupted record and either reconciles it or names the row that needs inspection. The public recovery test runs without an account, private ledger, VM or model call. It includes a damaged outcome and a second Start to check that recovery is idempotent.

This update keeps the dashboard ticket and manual resume behavior. A controller restart invalidates the old tab. Reopen the application from the menu.

## Rebuild and check the upgrade

From a clean checkout, with Python 3 and Node installed, run the following in the repository root.

```sh
cd foundry-lab
python3 -B verify.py
```

Both `verify.py` and a direct run of `cycle/pack.py` assemble a temporary installer, check the published snapshot, archive census, baseline configuration, TRACTOR inventory and 4,096 upgrade paths, then run the four dashboard variants and offline controller regressions. Only a passing candidate replaces `Foundry-Cycle.zip`. Stop on failure. An existing ZIP will still contain the previous version. The public tests use local fixtures and leave the live lab alone.

For release testing, install the Python Playwright package and set `FOUNDRY_TEST_CHROMIUM` to the path of a Chromium executable before running the same command. This adds [real mouse and touch checks](cycle/tests/popups.py) to the mandatory [dashboard checks](cycle/tests/panel.js). All browser requests use fixtures.

When rustc, gcc, nm and objdump are available the build also runs `cycle/tests/exports.py`. This checks host objects at size optimization and compares BBP output with an independent formula. For a pinned source tree, `bash cycle/tests/sqrt.sh /path/to/linux-7.3.8` checks both Rust arms against Linux C and the mathematical floor bound. `bash cycle/tests/power.sh /path/to/linux-7.3.8` compares both power implementations against Linux C and an independent left-to-right calculation modulo 2⁶⁴.

With GNU ld present, [object checks](cycle/tests/objcheck.py) also compare both readers on the five host objects and small linked fixtures, then exercise the receipt pipeline. These tests have no native or boot credit.

For a standalone host test outside the installed lab, use `bash cycle/tests/kbuild.sh /path/to/linux-7.3.8.tar.xz`. This maintainer test extracts the verified source into a temporary directory, builds the target and core with Kbuild and audits the five objects. It runs the power comparison on both Kbuild math objects. Append `full` to build and compare all three images twice. It requires the matching development tools, a non-root user and 4 GiB free in TMPDIR. JOBS defaults to 2 and accepts 1 through 4. It cleans up its scratch tree on exit. The lab controller always runs the full recipe in its isolated builder.

To repeat just the power test on trusted x86-64 Kbuild artifacts, pass the directory containing `check-candidate` and `check-corrected` as the second argument to `power.sh`. A third argument can name the matching reference `lib/math/int_pow.o`. The harness renames the C symbol in a temporary copy, checks that its machine code is unchanged and supplies the kernel return thunk only in the userspace test. Without the third argument it compiles the pinned Linux C body on the host. The comparison executes host code and gives no boot or timing credit.

## Source map

| Question | Start here |
| --- | --- |
| What runs during a turn? | [Cycle logic](cycle/src/cycle.py), [assembled controller](current/src/controller.py) and [turn packet](current/src/turn_packet.py) |
| How is an interrupted turn checked? | [Reconciliation](cycle/src/reconcile.py), [retry checks](cycle/src/retry_guard.py) and [recovery fixture](cycle/tests/recovery.py) |
| What reaches the next agent? | [Standing rules](cycle/src/AGENTS.md), [packet builder](cycle/src/turn_packet.py), [build summary](cycle/src/turn_evidence.py) and [handoff tests](cycle/tests/round6.py) |
| Which changes are permitted? | [Edit rules](cycle/src/edit_rules.py), [build worker](cycle/src/forge_build.py) and [pilot recipes](cycle/pilot/) |
| What do the buttons do? | [Panel](cycle/panel.js), [report windows](cycle/drawer.js) and [assembled dashboard](current/assets/index.html) |
| How does the upgrade fit together? | [Packer](cycle/pack.py), [integration](cycle/integrate.py) and [installer](cycle/installer.py) |
| Where are the original controls? | [Base controller](ForgeLab/src/), [guest](ForgeLab/guest/), [proof records](ForgeLab/proof/) and [ledger tools](testing/tools/) |
| Where can I check the evidence? | [7.3.8 diagnostic excerpts](research/7.3.8/), [TRACTOR inventory](research/tractor/KFT-TRACTOR-Plan.md) and [benchmark plan](research/final-benchmark.md) |

Edit the maintained sources under `cycle/`. The `current/` directory is a review snapshot of the assembled post-maintenance variant. The packer also uses `ForgeLab/`, `kf-turns/` and `lab-maint/` for historical inputs. Preserve their bytes. The packer uses the old integration functions and the frozen sources through Cycle 1.3.3 to reconstruct pinned rollback files. The maintained relay and packet live in `cycle/src/`. The older setup helper is retained for provenance. Run the Cycle installer only on a supported deployment.

Public evidence includes selected diagnostic records and reproducible inputs. It excludes the live ledger, account information, model transcripts, owner-specific configuration, VM disks and kernel images. Check every new result against its actual build identity. A diagnostic pass cannot release a kernel.
