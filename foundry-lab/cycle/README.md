# Foundry Cycle 1.7

A turn answers one question, checks a claim against a source quotation and proposes one change. The controller validates the proposal and runs the selected recipe in a disposable Linux build directory. Only a verified ledger append and matching journal entry allow handoff. Both models can see a compact implementation summary through lab.status. No signoff or promotion happens automatically.

## Upgrade a Turns or Cycle 1 through 1.6 lab

From a clean copy of the repository’s `foundry-lab` directory run this command as the desktop user. Leave Foundry open and idle. A saved failure without a running job can stay in place.

    bash cycle/upgrade.sh

The command runs [the package regressions](../README.md#rebuild-and-check-the-upgrade), checks the installed service and ledger, then runs the [stage 5 release test](tests/stage5.py). Only if every check passes and the installer hash still matches does it run `--install --setup`, verify the active service and reopen the dashboard. A failed rehearsal leaves the installed release and selection untouched. There is no sudo step.

To run only the rehearsal, first run `python3 -B verify.py` and then `bash cycle/tests/kbuild.sh auto full 5`. The test uses the lab’s pinned Linux archive, compiler, Podman command, half-host ceiling, disk reserve, two-hour limit and evidence verifier. It adds the power comparisons inside the same container. There is no network, guest device, model call, queue entry or ledger append. An owner pause, active lab work or Unreal stops the run. A lock prevents overlapping rehearsals.

Temporary build trees live under `~/.local/state/foundry-checks/` and are removed on exit. The small `stage5-*.json` reports retain the outcome and, on disagreement, both reader decisions. Successful reports include the compiler and time, pilot and evidence hashes, agreement counts by trial and arm, and instruction counts from the saved disassemblies. The `latest.json` pointer names the last report and its digest. Cycle 1.7 can show a matching report through `lab.status` under `implementation.release_test`. It exposes only the outcome, stage, pilot, digest and credit limits. The controller never selects these scratch images or awards boot credit from a report.

The installer recognizes both published Exchange editions and both desktop variants. It verifies the seed, ledger and installed file hashes. It pauses an open idle lab, waits for the checkpoint, updates the user controller and checks the new service. Only a lab open before setup can reopen automatically, with the same saved pause and a clear Unreal guard. A pre-existing owner or Unreal pause stays in force. Use **Resume** when ready. The installer never launches a paid model call.

The setup option also prepares the [standing rules](#what-each-turn-receives) and enables the [optional brief](#optional-research-brief) every turn. For an update without these preferences, choose **Pause & save** first and use `--install` alone. Close the previous dashboard tab after a restart. The launcher gets a fresh local ticket. Refreshing an old tab cannot renew it.

The installer and controller report 1.7. The pilot is identical to 1.6. A normal upgrade keeps the selected build. The release test cannot replace the ledger-backed builds.

In Run history, Turn history, Build details and Evidence, click or tap the background, use the red × at top right or press Escape to close. You can select text and scroll without closing the window.

The tab icon pulses between light and dark gray while turns or jobs run. A blue dot means a result or hold arrived while you were away. The pulse takes priority during a running batch. Returning to the tab clears the unread mark without submitting, resuming, retrying or approving anything. The first status snapshot treats existing history as read. Pausing or losing the connection stops the pulse. A returning tab fetches a fresh state after visibility changes or page restoration. Browsers may suspend animation while a tab is hidden.

Use --check for readback or --uninstall while paused to restore the previous files and keep receipts. Unknown edits stop installation. If no Linux archive is available, add --fetch-source to --install to cache the pinned 155 MiB tarball from kernel.org while paused. The default install makes no external downloads. No root privileges or host kernel changes are required.

This is an update for an existing owner deployment. A clone alone lacks the original private testing vault, accounts, offline guest image and user services.

On a 1.2 upgrade the installer checks the latest blocked native receipt locally. If the stored log matches its digest, it reports whether the candidate stopped on the math instruction audit after three visibility warnings. It never prints the log body. Missing or changed evidence leaves the diagnosis unverified. This check does not add a ledger entry.

Select **Latest handoff**, **4 turns**, then **Start turns** for the new pilot. If **Set aside #N** appears, check the row and confirm to retain the old selection without current credit. Then choose **Start turns** again. A normal upgrade does not archive an owner selection. A conflicting or incomplete record still needs inspection.

A clean batch builds the native baseline, adds `crc16` and `crc7_be`, then reviews the result. The batch may stop earlier. Qualification remains separate. A prior Euler failure retains zero credit. This release leaves that investigation open.

## Start again at three helpers

Use this command once, from the same directory, with no guest or turn in progress.

    bash cycle/upgrade.sh --fresh

This opt-in command verifies the package, installed controller and ledger, updates the lab, and resets the series while paused. It preserves existing standing rules and research preferences. A verified 1.6 or 1.7 installation has the same pilot, so the reset skips the separate stage 5 rehearsal. Upgrades from earlier versions still require that rehearsal. The installer prints the reset result and, if available, a local diagnosis of the most recent failed qualification from its hash-checked recording.

After installation, **Build details → Reset to three helpers** gives the same clean start in an open, idle lab. Confirm once. The reset starts no model, build or boot. It takes effect when the owner event commits to the journal. A new private directory under `~/.local/state/foundry-lab/cycle/series-<id>` tracks this series. Old artifacts stay in place without a second copy. Ledger numbering continues. Previous selections, claims, answers, generated edits and qualification credit do not carry forward. Historical jobs are still visible in Run history. Releases before 1.7 do not understand this boundary.

Choose **Start turns** to rebuild `int_pow`, `int_sqrt` and `num_digits` from the pinned pilot before adding either CRC helper. To include qualification after eligible changes, select **16 turns + auto qualify**. A manual qualification before the first native build tests the original diagnostic archive. Promotion stays on hold.

## Independent object checks

The production builder compiles the standard-library-only Rust reader under `/work` before any kernel work. It records the source, binary, compiler-output hashes and compile time. The two readers independently reconstruct the export set, undefined names, object digest, symbol sizes, relocations and linked bytes. Python still checks archive membership, probe calls and instructions. Every code section must be fully covered by disassembly and each return thunk must occupy the displacement of a direct jump. The fixed list is never expanded from an object being evaluated.

Each object has a `.kbuild.json` record and paired `.audit.json` and `.objcheck.json` records. A disagreement names its object and field. Both decisions are retained in the arm directory and emitted together in the retained failure log before the disposable files disappear. The controller checks exact record fields and types, compares each decision to the arm’s records, and binds both trials and the compiler receipt into the selected result. At stage 5 each trial covers four candidate and one corrected prelink object, followed by one reference and four objects per Rust arm. The two trials cover 28 comparisons in total.

## What each turn receives

The two clients have one model call per turn and no file tools. Use the filenames in `cycle.handoff_files` for the next question. The `P` entries include the pilot source, `audit.py`, the flag gate, BBP and the prelink and build checks from `forge_build.py`. The Rust reader is represented by its exact relocation excerpt and the full file hash. The pilot excerpts stay available across success and failure. A file ID can move. The ranked `F` excerpts can change every turn.

A turn reads [AGENTS.md](src/AGENTS.md) in full on every call. The installer ships the rules. No owner setup is needed. To replace them for automatic turns, put a private, owner-controlled UTF-8 file of at most 8,192 bytes here.

    ~/.local/state/foundry-lab/KernelFoundryTesting/inbox/shared/AGENTS.md

The optional file replaces the bundled guidance in a turn. `--install --setup` copies the shipped rules into a new file or prepends only missing bullet lines to an existing one. It sets owner-only mode 0600 and saves any prior bytes under `~/.local/state/foundry-lab/cycle/previous-rules-<sha256>.md` before changing the file. Repeating setup preserves existing lines. An oversized or redirected file is left alone with a notice.

The controller uses the bundled rules when this optional file is absent. If the override fails its ownership, size, privacy or encoding checks, the brief status reports a fallback. The manual vault guide at the testing root stays private. Each new automatic row records the SHA-256 of the exact rules sent. Its receipt identifies the source. These rules guide research and cannot expand controller permissions or serve as evidence.

After a pilot change, `cycle.maintainer_note` explains the most recent applicable stop from a different pilot. A capacity stop or other blocked row on the current pilot no longer hides that note. It includes the old and new pilot IDs, receipt digest, recorded log digest when available and the applicable release evidence hashes. For a 1.2 stop like #79, the controller checks the private log against the ledger before confirming the trial, warnings and terminal audit error. The panic calls came from an [independent reproduction](../research/7.3.8/cycle-1.3.json). The note remains available after a later link has cleared the incident. An unknown stop gets no inferred diagnosis.

With a selected native build the controller rechecks the evidence before the model call. `cycle/build-receipts.json` is a citable summary capped at 16 KiB inside the existing 230,000-byte prompt. It gives both trials, arm-specific object hashes, function sizes and original and linked hashes, relocation types and offsets, compiler identity, console digest and diagnostic verdict. The raw output directory stays local. Use the source excerpt and summary together.

- `check-candidate` prepares math, BBP and both CRC objects. `check-corrected` prepares corrected math. A prelink match covers only objects used in the corresponding arm at that stage. Stage 3 includes no Rust CRC in the images.
- `verify_prelink` requires byte equality between the measured object and the corresponding linker input. `audit.py` separately checks function bytes after resolving allowed relocations. Linked functions can have different hashes from the original bytes.
- Each new linked row names rustc, GCC and bindgen from the build output. The summary binds their version files and checks the Rust compiler against per-object receipts. A review names its selected row. Before the native script runs, a container probe saves numeric versions and version-output hashes in the private log. A failed attempt can use that record even if its temporary directory vanished. A failure before the probe can still have no versions. A vendor string with a slash uses the numeric version while retaining the file hash. A post-link summary failure holds the receipt separately, retains the verified manifest digest and allows a normal retry. An incomplete receipt cannot select an image.
- The controller hashes the summary on new builds and checks it on readback, recovery and qualification. Older selections use a fresh readback explicitly labeled as such. No old row is rewritten.

## Optional research brief

A separate brief can accompany the standing rules.

    ~/.local/state/foundry-lab/KernelFoundryTesting/inbox/shared/RESEARCH.md

No file is required. To share a report, put UTF-8 Markdown in that exact file. Keep it within 65,536 bytes, owned by your account and writable only by you. Use a regular file with no links. Only the two named Markdown files are read from this drop location. Remove the file to stop future delivery. A blank, unsafe, oversize or unreadable file is skipped. The dashboard shows brief status. If the full text cannot fit alongside primary evidence, it can be skipped.

With `--install --setup`, both agents receive eligible content as untrusted context on every turn. This consumes additional prompt tokens when a brief is present. The option never creates or edits RESEARCH.md. Remove `~/.local/state/foundry-lab/cycle/research-every-turn` to restore the default delivery schedule.

By default each local agent receives the content on its next eligible turn. The receipt records the SHA-256. Once that agent has a recorded receipt for those bytes, repeating the same content is suppressed. If a turn ends before recording, the file can be sent again. Only include material you intend to share with both model providers. Normal run records still apply. There is no new watcher, archive, background job or automatic turn charge. Dropping a file cannot start work, inject a web chat, establish a finding or expand the allowed pilot actions.

## Interrupted turns

**Start turns** checks for a committed handoff whose build was never selected. It verifies the claim, matching ledger and journal entries, receipt, staged inputs and build outputs. When they agree, it finishes selecting the build without resubmitting the recorded turn. A recovered result belongs to the earlier batch and earns no automatic qualification credit in the new one. Start may then use a model for the next step.

If the lab reports a Documents conflict, the controller keeps the owner's edit, saves the verified selection and stops the batch. Compare the indicated mirror with the lab copy. Resolve your own edits separately. A missing journal link, conflicting claim or changed build keeps the affected row on hold. Preserve the run folder and both copies of the evidence. Inspect the named row before continuing. Never repeat the record to fix a missing journal link.

If only the journal link is missing, compare the original claim, vault receipt and ledger row. Check for an existing matching note before posting anything. With the original actor, restore just the exact missing text using Exchange `note` with action `note`. Substitute the row’s full hash and literal note, preserving line breaks. Do not submit another `record`. A newer handoff, a duplicate, a conflict or text exceeding the adapter limit needs separate inspection.

```text
KFT738 #<row> <full hash> | <case> <state> | HOLD
<original ledger note>
```

- **Temporary stop.** The controller checks resources before calling the model and immediately before building. A recorded capacity or container launch failure can be retried with a normal Start once conditions improve. There is no automatic retry.
- **Retry once.** An unchanged failed native, CRC16 or CRC7 step stops before a model call. The comparison includes stage, action, helper, previous build, inputs and toolchain fingerprint. A changed recipe or environment gets a fresh check. An explicit retry authorizes one turn for the indicated failure, records the decision in the journal and keeps every audit active. The controller also checks the actual proposal before compilation.
- **Set aside #N.** Inspect the indicated stale or older-recipe result first. Confirmation records an owner event and preserves its evidence without selecting the stale result. Retiring a recognized earlier pilot archives its selection. Start separately to recheck the newest result or create a new native baseline. A verified legacy research receipt can finish its pending claim without selecting a build. Missing or mismatched evidence keeps the hold.
- **Diagnosis.** Read `turns/runs/<run>/build.log` under the lab state directory when available. The following packet includes the failed row and log hash, the last trial and up to 4,000 trailing characters when the log matches and passes privacy checks. It includes the current BBP, audit, flag gate and optimization setting for comparison. Changes to the pilot recipe remain maintainer work.

Journal lookup verifies the chain with no 512-event cutoff. A previous Cycle analysis can supply up to 9,000 characters of context. A new reported result still needs a primary quotation. Exchange 2 allows 4,000 characters per note and 32,768 per receipt. The older adapter keeps its 1,600-character note and 32,000-byte receipt budget. Question overlap is advisory and can miss paraphrases. The original question stays in the record.

## Automatic handling of failed guest checks

The worker processes saved failures after an update or restart and after new attempts. It waits for an open lab and respects the pause, Unreal, cleanup and resource checks. It compares the job against its journal snapshot and checks the saved serial digest when recorded. A changed log or job requires inspection. A failed job stays available in Run history with its attempts and logs.

Manual and automatic direct KVM qualification share one retry budget per job. The worker can repeat a slot after a clean process exit with a missing Euler value and a matching PID 1 start, or when the startup line alone is absent, joined to another line or split by the kernel’s init announcement. In the latter case it requires a valid Euler result and child exit, ordered rounds, clean summary, restart and the expected CRC diagnostic for a native image. It rejects conflicting identities and diagnostics. The selected build, kernel and configuration must match. A missing start marker by itself does not mean the guest failed to run.

The [retry](src/quiet_boot.py) gets a fresh tag and recording. When the pinned bundle and static GCC are available, a small guest launcher waits two seconds as PID 1 before executing the original init. The init and Euler executables stay byte-identical. Only the repeated slot uses this timing control. The receipt records the inputs and delay or the reason the original probe was used. A pin mismatch stops the check. The full validator still applies. A failed attempt stays uncredited. A failed repeat frees the queue without requesting another model call.

After the queue settles, use **Latest handoff** with **Start turns** or **Retry this turn** for an interrupted input. Select **16 turns + auto qualify** to request a separate qualification after eligible changes. Automatic guest recovery does not initiate or extend a model batch.

## Day-to-day use

- **Start turns** alternates the signed-in clients. Each receives selected evidence and source excerpts. Both clients use existing account allowances. The build has no network. The first step stages native Kbuild with the three math helpers. The next two steps can add crc16 and crc7_be. Each packet lists editable helpers. The list is empty until the baseline is selected. The agent can then propose edits to corrected math bodies and integrated CRC step functions. Supply the changed body alone, without comments, signature or enclosing braces. An editable `int_pow` loop must end with `exp >>= 1;`. Changes to parity, signatures, diagnostics and the build recipe require a maintainer. A completed pilot stops. Missing evidence or a failed check stops work with a reason.
- **Run qualification** checks the displayed build. The original selection uses the already packaged diagnostic images. A new selection uses matching fresh images. Four direct KVM boots run C, parity Rust, corrected Rust and corrected stress. The expected INT_MIN widths are 2, 2, 11 and 11. The guest must satisfy the pinned arithmetic, boot, warning, taint and shutdown checks. Fresh images also need an in-kernel CRC probe. The ordinary test queue keeps the original bundle.
- **16 turns + auto qualify** is a maximum. A clean batch can finish early. It queues one qualification only after a new native build, helper integration or changed executable code has passed the build checks. Reviews alone, duplicate questions alone, a failed batch, Stop, Pause or Unreal cannot trigger it. Other batch sizes use the separate button.
- **Stop after this turn** keeps the current turn. **Pause & save** interrupts work and closes MCP. Confirmed results persist. A partial build earns no credit. A partial guest replays its unfinished boot on manual resume. The original cause of a pause and current Unreal activity are displayed separately.
- **Build details** distinguishes the archive census, compiled helpers, linked helpers and the latest matching completed qualification. A dash means no credit. Results remain diagnostic. The full distribution matrix, 168-hour endurance run and owner-operated final benchmarks remain separate.

## Inputs and outputs

Native execution targets an x86-64 Arch/CachyOS host with rootless Podman, cgroup v2, an existing Linux build toolchain, matching Rust compiler and rust-src, Clang and libclang, bindgen and the exact Linux 7.3.8 archive. The dashboard shows missing inputs. The builder needs at least 8 GiB within the existing half-host limit and requires 3 GiB of free disk before a build. It checks a 2 GiB reserve during the build and before unpacking. Other processes can consume that space concurrently. Existing evidence is retained. No toolchain or package is installed by this update.

Archive SHA-256 is 92e118f37ec9971bb20f91144cc5907fac4af7899f60109681ce2462e0e22eec. The old config is a negative control with Rust disabled. Each trial gets its own build directory. The three arms use the same new config and probe. Before linking, Kbuild prepares the real target and core, then the builder audits both math objects, BBP and both CRC objects. Only the current stage contributes helpers to the linked images. A failed check prints the failing object and reason. Each successful trial stores full object-build output in `out/<trial>/check-<arm>/kbuild.log.gz`. The main log folds repeated bindgen warnings by module and message, ignoring their timestamps. It keeps at most 4,096 recent keys or 4 MiB of key bytes. Older warnings can reappear after eviction. The 32 MiB console limit still applies after the last write. When an image fails, a named audit stop takes priority, followed by the first specific compiler or linker error. The make exit line is a fallback. Rust and C compiler warnings, objtool diagnostics and audit failures still block the build. The builder saves a config diff, native flags, commands, objects, relocations, disassembly and linked-byte receipts. It verifies two trials before selecting a build.

The controller keeps private inputs and receipts under ~/.local/state/foundry-lab/turns/runs and selected build and qualification records under ~/.local/state/foundry-lab/cycle. The testing ledger and owner mirror stay in their original locations. Keep run data and sign-in files off public remotes. The research ledger records turns. The controller journal and immutable job snapshots record qualification attempts independently. Do not edit the ledger or use a synthetic fixture as lab credit.
