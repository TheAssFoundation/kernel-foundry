# Standalone Cycle 1.11.10

This overlay upgrades the pinned 1.8.2 installation. Keep the archive and the private installation backup. The older installers elsewhere in this repository describe earlier releases and can restore proxy dependencies. Do not run them against this installation.

## VM endurance

After a matching 4/4 qualification with every linked replacement checked, choose **Start endurance** in Research & implement and confirm the build. This reserves the local worker for one continuous corrected-arm KVM guest. The guest exercises memory, arithmetic and SMP every 30 seconds for 168 hours, then completes the standard eight stress rounds. The controller checks the guest sequence, elapsed time, heartbeat, original probes, warning count and shutdown. Missing prerequisites leave the control disabled. A missing endurance init aborts before boot.

**Pause & save** ends the attempt. Unreal, an interrupted guest, a controller restart or a failed check cannot carry partial uptime to a new run. Keep the job ID for `foundry-lab evidence --job ID --json`. Restart explicitly from zero. The qualification remains separate. Endurance leaves promotion on HOLD for independent review and hardware comparison. No host installation or automatic promotion occurs.

## Reading progress

The configured percentage counts distinct linked replacements in the selected image. Direct checks use the last matching qualification. A new run has its own job ID and must earn its own result. Sweep slots count final verified boots across retained images, including repeated timing and soak samples. A complete set of slots can still leave coverage incomplete.

Conversions take priority. After conversion, object and parity reviews run without a separate button for all supported linked helpers. Next come individual verified serial records from the latest finished sweep for this series and selection, selected image first. The controller validates the plan, replays serial evidence and checks probes. Historical reviews cannot switch builds, grant boot credit or raise the conversion percentage. Each recorded attempt can contribute one review. A new sweep can supply additional evidence. Inspect the pending count before requesting a long batch. If work runs out, fixed runs report incomplete and continuous runs wait without inference.

`python3 -B regress.py --case evidence` requires a finished matching sweep and at least 16 unused serial records. It replays a private copy with simulated providers, no new guests. The browser and admission matrices check 966 plans independently up to dispatch. The full controller fixtures run selected paths through fake clients.

## Fixed batches

Select turns per batch and 1–16 batches. Pick **Qualify once · no AI** or **Manual qualification**. Selecting 16 turns defaults to automatic qualification. For example, `foundry-lab turn start --provider codex --limit 8 --batches 2 --qualify --json` requests two groups of eight distinct verified turns and one final local qualification. Use `--no-qualify` for manual operation. The controller freezes one run identity, provider and model map across all groups. The next group continues from the last verified ledger head. The active run survives a dashboard reload. The dashboard remembers the repeat count and qualification preference per turn size in this browser. Start from defaults to Latest handoff. Next ledger update deliberately waits for an external record and matching journal entry. Resume saved batch retains its original settings.

Activity records each intermediate boundary and identifies automatic and manual jobs. A held or incomplete run reports its verified count and reason. A separate manual qualification does not finish missing research turns. Repeats cannot create new work when the evidence queue is exhausted. An explicit retry starts a new plan. Continuous mode keeps its own checkpoints.

An invalid ordinary research proposal gets at most two new attempts on the same ledger input with the same actor and model. Malformed answers consume allowance but earn no verified turns. Login failures, provider limits, stops, single diagnostic reviews and uncertain commits do not trigger automatic resubmission. Recoverable KVM capture faults and an isolated early PIT calibration warning allow up to two reboots of just the affected qualification slot. Only a new clean recording earns credit. Numeric disagreements and conflicting evidence stay failed. Prior failures remain in the journal.

Short, unique and exact supplemental lines of 10–11 characters can be retained in analysis without citation credit. A full primary citation is still required. The controller can use a complete opening sentence for a long challenge and keep its full wording in analysis. Both the original and normalized responses are retained privately on changes. Invalid evidence still holds the run.

## Regression command

From `foundry-lab/standalone`, run `python3 -B regress.py`. The default quick suite tests the current Python, shell and dashboard scripts, census, batch rules, serial validation, deterministic boundary vectors, and sweep restart and cancellation. It needs Python 3, Bash and Node. It works without a private base or guest access. Every synthetic guest and result stays in a temporary directory.

For the deeper tests, run these from the same directory on the desktop.

```bash
python3 -B regress.py --suite batches
python3 -B regress.py --suite offline
python3 -B regress.py --case rollback
```

`offline` includes `quick`, `controller` and `dashboard`. The last two use Bubblewrap, the archived pilot receipts and the verified private 1.8.2 base. The script checks initial backups against `base.json`. You may also supply `--base /path/to/original`. The conversion, history and rollback cases require both retained expansion builds. They fail if the required evidence is missing. With an expanded selection, the conversion fixtures create a fresh series only in the disposable namespace and replay the three pilot links with synthetic clients and an isolated qualification. The batches suite covers policy, repeated groups, restart, pause, lost acknowledgement and dashboard submission through simulated completion. The dashboard case records synthetic states in a private browser profile. No real providers or guests are called. Offline runs freeze source and scripts before the first case and record their SHA-256 values in `source.json`. The dashboard capture directory is printed in `dashboard.log`. Each run saves a distinct directory under `out/requalify`, including `summary.json`, individual logs, elapsed seconds, exit status and a per-case rerun command. A failed test leaves subsequent cases enabled. Only an entirely successful run exits zero.

For an authorised **live** four-boot test only, close Unreal and pause the idle lab first. Run `python3 -B regress.py --suite live --allow-kvm`. It calls `qualify-once`, verifies the selected build and restores the pause. This costs CPU and memory and creates a real qualification receipt. It does not run endurance, change the selected build, start a sweep or call a model. If a full sweep is active, wait for it to finish first.

## Staged run control

Keep the private 1.8.2 base. The following commands use a throwaway controller, archived stage 3/4/5 proof files and synthetic client processes. They need the matching pilot archive and a verified selection. No client login, kernel rebuild, installed update or real guest is involved. The browser test uses Brave over pipes, a fresh profile and a fixture transport to the isolated controller. The test buffers one screenshot per observed count and encodes at one second per frame. Keep the output private.

```bash
bash test-control "$original_base"
bash test-control "$original_base" dashboard
```

A matching four-slot pass with complete probe evidence closes a finished bounded batch. Start next batch uses the selected provider and model with fresh counters. The controller preserves prior turns and the qualified build. It archives an older rejected claim only on the same input. A failed qualification or a later rejected attempt keeps retry available. A completed fixed batch does not start another batch automatically.

The controller accepts 1, 2, 4, 8 or 16 verified turns. The CLI defaults to one turn. An explicit `--limit 0` keeps the relay open and returns null remaining. Fixed 16 automatically qualifies the eligible selection, including an unchanged image. Continuous mode checks outstanding work at every 16 verified receipts and once on natural exhaustion of a dirty partial window. It releases the relay before waiting. Stop, manual pause and Unreal activity inhibit new admissions. A failed linked candidate is quarantined if the controller can verify the prior passing selection. Without a trustworthy base the run holds for inspection. That request checks the ledger suffix, series, selection history and exact build. Its ID is stable per series, batch and checkpoint boundary. Inspect the displayed job ID and state after a lost response. Four matching verified KVM slots are required for qualification. A separate diagnostic review uses one turn.

`--codex-model ID` and `--claude-model ID` select exact IDs. Omit the option to inherit clients.json and legacy defaults. An empty string omits the provider's model flag. The controller freezes both choices before a batch. The dashboard remembers local choices. Claude aliases are passed to --model. Account access is unverified. For a held input use Retry this turn, review the exact next route and choose Confirm retry. The previous stop remains historical. Run qualification uses KVM only. Retry + handoff requests a model review only on failure. Codex receipts record the CLI startup selection and a digest of the client log. The controller holds missing, conflicting or rerouted selections. Server identity remains unknown. Existing Codex history keeps credit when its saved request and CLI selection agree.

When an owner stop interrupts a client call after verified work, choose **Resume at turn …** to retry the same input using the saved models and checkpoint. Confirming makes another client call. **Start new batch** starts a separate count. A stale attempt or a pending write cannot use this retry path.

After the three pilot stages the controller derives eligible conversions from the frozen reference mapping. It first replaces lcm while retaining the C lcm_not_zero definition, then converts the latter. Both use unsigned 64-bit arithmetic. No model supplies the name or program. The new paired probe changes the reference identity at stage six. A second map and a new qualification are required. Unsupported originals cannot earn credit. The fallback research queue contains 25 separate object checks over the five pilot functions. Check identity includes the selected build, manifest, target and question. The ledger preserves completed checks. The per-series questions.json file is a derived queue. New work reuses verified results and cannot repeat a check against an identical selection. Continuous mode waits at exhaustion. `turn extend` requests five parity dependency checks while idle. `turn resume` continues an eligible stopped or incomplete batch with its frozen provider choices. Inspect a rejected attempt before retrying. Start a new batch to change provider. No automatic retry of a client call.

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

## Local qualification and sweep

`~/.local/bin/foundry-lab qualify --json` queues the selected integrated image. The controller replays retained qualifications, identifies outstanding functions and reruns the selected comparison, parity, correction and stress probes. Only verified linked originals count toward conversion. Boot success, observed execution and direct test credit are separate. Each supported conversion has a controller-owned probe. Missing tests remain explicit, and never count as a qualified replacement. A diagnostic failure stays on HOLD.

`~/.local/bin/foundry-lab requalify --all --json` explicitly requests fresh runs against every compatible retained image set plus the original bundle. The job can take an hour or more. The direct KVM plan excludes nested images, TCG, host hardware and endurance. A missing reference, incompatible recipe or absent targeted test remains visible. The initial estimate is 58 direct KVM slots per distinct image set. The dashboard button and CLI use the same queue. No model or network discovery is required. Keep the lab idle for admission. Repeat while active to rejoin. A new request after termination starts a separate run.

```bash
lab=$HOME/.local/bin/foundry-lab
"$lab" requalify --json
"$lab" requalify pause --job "$id" --json
"$lab" requalify resume --job "$id" --json
"$lab" requalify cancel --job "$id" --json
"$lab" requalify evidence --job "$id" --json
```

Keep exports private. The plan and per-slot receipts live under `~/.local/state/foundry-lab/sweeps/$id`. Resume rechecks frozen inputs and completed logs. A changed runtime needs the matching installation for resume. Interruptions receive no pass. Use the evidence command for historical runs. Only a current matching qualification can satisfy wait or report. The sweep cannot select an archived build. An uncovered original remains untested and the full sweep stays incomplete even if the four diagnostic slots succeed. A warning or observed mismatch fails the applicable run. The 168-hour endurance test, hardware comparison and final review are separate owner gates.

## Targeted clock and historical recovery

The timing changes introduced in 1.11.2 remain in 1.11.3. Fresh direct sweeps freeze a launcher built from the pinned guest/start.c. Two Linux KVM_GET_TSC_KHZ reads on fresh default vCPUs must agree. A fresh read before each launch must match. The command line supplies that rate as tsc_early_khz. Linux still attempts fast PIT calibration. A nonzero early rate avoids the unreliable slow PIT path when fast calibration fails. Do not reuse this contract with explicit guest TSC scaling. The serial checker requires the frozen argument and still fails on any KF KMSG warning. Old plans keep their old contract. Timing samples across the change are separate.

For the original three pilot receipts, the archived pilot directory must hash to the recognized original recipe and match the ledger-bound input. Recheck both trial trees against a separately validated newer build with identical manifest. Compare compiler version files, Kbuild commands, objects, relocations, images, ELF and control results. Text disassembly and compressed build logs can vary and are excluded, as are the newer reader receipts absent from the old build. The reader proof comes from the identified matching build. No old script runs or gets retroactive reader credit. Distinct recipe IDs keep independent guest cases. Missing or changed evidence remains a gap.

Run `python3 -B regress.py --case history` for the offline check with archived evidence. For an explicitly authorized diagnostic with the installed controller paused and idle, use `python3 -B pit_replay.py --allow-kvm "$original_base"` from this directory. This targets the three failures from 25a83eda0115 and three historical quartets only. It stages from the initial verified backup and writes a private plan, serial logs and results under out/pit. Creating `stop` inside the new run directory interrupts the test. This diagnostic does not modify live qualification or resume a sweep.
