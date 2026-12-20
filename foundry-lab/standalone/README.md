# Standalone Cycle 1.10.0

This overlay upgrades the pinned 1.8.2 installation. Keep the archive and the private installation backup. The older installers elsewhere in this repository describe earlier releases and can restore proxy dependencies. Do not run them against this installation.

## Staged run control

Keep the private 1.8.2 base. The following commands use a throwaway controller, archived stage 3/4/5 proof files and synthetic client processes. They assume the five-helper selection and matching archive are present. No client login, kernel rebuild, installed update or real guest is involved. The browser test uses Brave over pipes, a fresh profile and a fixture transport to the isolated controller. The test buffers one screenshot per observed count and encodes at one second per frame. Keep the output private.

```bash
bash test-control "$original_base"
bash test-control "$original_base" dashboard
```

A matching four-slot pass closes the finished batch. Start next batch uses the selected provider and model with fresh counters. The controller preserves prior turns and the qualified build. It archives an older rejected claim only on the same input. A failed qualification or a later rejected attempt keeps retry available. No client starts automatically.

The controller accepts 1, 2, 4, 8 or 16 verified turns. The CLI defaults to one turn. An explicit `--limit 0` keeps the relay open and returns null remaining. Only 16 requests automatic qualification. That request checks the ledger suffix, series, selection history and exact build. Its ID is stable per series and batch. Inspect the displayed job ID and state after a lost response. Four matching verified KVM slots are required for qualification. A separate diagnostic review uses one turn.

`--codex-model ID` and `--claude-model ID` select exact IDs. Omit the option to inherit clients.json and legacy defaults. An empty string omits the provider's model flag. The controller freezes both choices before a batch. The dashboard remembers local choices. Claude aliases are passed to --model. Account access is unverified. For a held input use Retry this turn, review the exact next route and choose Confirm retry. The previous stop remains historical. Run qualification uses KVM only. Retry + handoff requests a model review only on failure. An unreported provider model stays unreported.

The three implementation stages precede 20 distinct object checks across five functions. Check identity includes the selected build, manifest, target and question. The ledger preserves completed checks. The per-series questions.json file is a derived queue. New work reuses verified results and cannot repeat a check against an identical selection. Continuous mode waits at exhaustion. `turn extend` requests five parity dependency checks while idle. `turn resume` continues an eligible stopped or incomplete batch with its frozen provider choices. Inspect a rejected attempt before retrying. Start a new batch to change provider. No automatic retry of a client call.

### Conversion inventory

The summary separates the five linked pilot helpers from the fraction of C functions in the configured reference kernel. For the 7.3.8 reference, use `python3 -B map_inventory.py RECEIPT_DIR` from this directory to replay the frozen GNU ld map and ELF section records. The receipt directory contains `active.json`, `mapbuild.log`, `vmlinux.map.gz` and `linked.jsonl.gz`. The replay writes a candidate cache beside its inputs. Keep these private. Verify the live series and image identity before installing a cache. The earlier name-only `inventory.freeze` is limited to unambiguous fixtures.

Capture inside the guarded RAM recipe before the tree disappears. Enable the final GNU ld map without changing the config, require a matching image and original ELF digest, then run `python3 -B collect_inventory.py TREE RECEIPT_DIR ORIGINAL_ELF_SHA256`. Keep the map compressed beside the records. For this run the private recipe and exact input hashes are under `out/deploy1022/`. Only C source mappings from vmlinux.a and arch/x86/lib/lib.a are eligible. Follow objcopy for startup PI members. Match the final symbol at its input section base plus object offset. Exclude diagnostic objects, compiler prefixes, unlinked weak definitions, modules and non-C objects. Collapse aliases and compiler clones per source and object. This counts emitted C functions including generated C. Inlined-only functions have no separate credit.

## Read-only operator checks

```bash
lab=$HOME/.local/bin/foundry-lab
"$lab" doctor --json && "$lab" status --json && "$lab" jobs --json
"$lab" diagnose --latest --json
"$lab" verify --json
```

The dashboard is optional. The owner client speaks directly to the existing loopback controller. Worker operations use a new isolated Python process per local verb. The journal, tracker and gate remain separate. Manual qualification needs neither model. A turn needs the selected client, and alternating mode needs both. Two turns with one provider remain two reviews by that provider.

## Migration and qualification

From this directory on the desktop, run `bash stage-test` before `python3 -B migrate.py upgrade`. The stage uses a private namespace, a copied state directory and read-only build receipts. It runs the controller twice and then uses a synthetic guest and unavailable model clients. It needs a paused, idle installation. It checks the latest failure or the explicit no-failure response and exercises diagnostics with synthetic failures. After installation use `bash stage-test BACKUP/original` and `python3 -B migrate.py refresh BACKUP` with the initial backup. The launcher and unit remain in place. The migration saves the journal via SQLite backup and copies the private mirror before switching the application. It rehearses rollback before new work. Keep backups private. For a refresh rollback, run `python3 -B migrate.py rollback REFRESH_BACKUP` while paused. It swaps only application files. The original rollback refuses changed job history and requires restored legacy units. Never replace newer state with backup data.

`bash qualify-once` runs one real qualification and restores the pause. This starts disposable KVM guests using existing images. Inspect its printed evidence directory. `wait --job ID --timeout 180 --json` returns 0 for a verified current pass, 1 for failure, 2 for blocked or cancelled, 3 for timeout and 4 for unavailable or invalid evidence. Read `evidence --job ID --json` and `report --job ID --json` even on failure. Never repeat a submit on a lost response without reconciling the queue. `diagnose --latest` finds the latest failed qualification within this series even after a pass. Raw logs and packets are private and untrusted.

On December 20 the first live sweep preserved seven interleaved final rounds and one diagnostic retry. No slots were credited. The follow-up used the same kernel images with the original startup delay and Euler drain, plus a separately built guest init that drains stdout before reboot. The stock init was a Debian build and did not reproduce byte-for-byte with the local compiler. The new probe records both identities. The follow-up passed four slots without retry. This does not prove the cause of the older missing Euler value. Promotion stays on HOLD.

This branch does not supply a clean installer from an empty home, a system service uninstaller or a new release of the historic generators. Keep the two user units and system bridge distinct. Verify ownership before any service removal. No host kernel changes.
