# Foundry Cycle 1

A turn answers one question, checks a claim against a source quotation and proposes one change. The controller validates the proposal and runs the selected recipe in a disposable Linux build directory. Only a verified ledger append and matching journal entry allow handoff. Both models can see a compact implementation summary through lab.status. No signoff or promotion happens automatically.

## Upgrade an existing Foundry Turns lab

Close out the queue, choose **Pause & save**, and wait for the lab to report a saved pause. Run as your normal desktop user.

    python3 -I "$HOME/Downloads/Foundry-Cycle.zip" --install

The installer recognizes both published Exchange editions and both desktop variants. It verifies the seed, ledger, installed file hashes and idle guard. It restarts only the user controller. The paused controller keeps MCP offline. Open Foundry Lab again from the application menu to get a new dashboard ticket. Resume when ready.

Use --check for readback or --uninstall while paused to restore the previous files and keep receipts. Unknown edits stop installation. If no Linux archive is available, add --fetch-source to --install to cache the pinned 155 MiB tarball from kernel.org while paused. The default install makes no external downloads. No root privileges or host kernel changes are required.

This is an update for an existing owner deployment. A clone alone lacks the original private testing vault, accounts, offline guest image and user services.

## Day-to-day use

- **Start turns** alternates the signed-in clients. Each receives selected evidence and source excerpts. Both clients use existing account allowances. The build has no network. The first step stages native Kbuild with the three math helpers. The next two steps can add crc16 and crc7_be. Further edits are limited to the bodies of those helpers. A completed pilot stops. Missing evidence or a failed check stops work with a reason.
- **Run qualification** checks the displayed build. The original selection uses the already packaged diagnostic images. A new selection uses matching fresh images. Four direct KVM boots run C, parity Rust, corrected Rust and corrected stress. The expected INT_MIN widths are 2, 2, 11 and 11. The guest must satisfy the pinned arithmetic, boot, warning, taint and shutdown checks. Fresh images also need an in-kernel CRC probe. The ordinary test queue keeps the original bundle.
- **16 turns + auto qualify** is a maximum. A clean batch can finish early. It queues one qualification only after a new native build, helper integration or changed executable code has passed the build checks. Reviews alone, duplicate questions alone, a failed batch, Stop, Pause or Unreal cannot trigger it. Other batch sizes use the separate button.
- **Stop after this turn** keeps the current turn. **Pause & save** interrupts work and closes MCP. Confirmed results persist. A partial build earns no credit. A partial guest replays its unfinished boot on manual resume. The original cause of a pause and current Unreal activity are displayed separately.
- **Build details** distinguishes the archive census, compiled helpers, linked helpers and the latest matching completed qualification. A dash means no credit. Results remain diagnostic. The full distribution matrix, 168-hour endurance run and owner-operated final benchmarks remain separate.

## Inputs and outputs

Native execution targets an x86-64 Arch/CachyOS host with rootless Podman, cgroup v2, an existing Linux build toolchain, matching Rust compiler and rust-src, Clang and libclang, bindgen and the exact Linux 7.3.8 archive. The dashboard shows missing inputs. The builder needs at least 8 GiB within the existing half-host limit and reserves 2 GiB of storage before starting. Actual usage depends on the build. No toolchain or package is installed by this update.

Archive SHA-256 is 92e118f37ec9971bb20f91144cc5907fac4af7899f60109681ce2462e0e22eec. The old config is a negative control with Rust disabled. Each trial gets its own build directory. The three arms use the same new config and probe. The builder saves a config diff, native flags, commands, objects, relocations, disassembly and linked-byte receipts. It verifies two trials before selecting a build.

The controller keeps private inputs and receipts under ~/.local/state/foundry-lab/turns/runs and selected build and qualification records under ~/.local/state/foundry-lab/cycle. The testing ledger and owner mirror stay in their original locations. Keep run data and sign-in files off public remotes. The research ledger records turns. The controller journal and immutable job snapshots record qualification attempts independently. Do not edit the ledger or use a synthetic fixture as lab credit.
