# Standalone Cycle 1.9.0

This overlay upgrades the pinned 1.8.2 installation. Keep the archive and the private installation backup. The older installers elsewhere in this repository describe earlier releases and can restore proxy dependencies. Do not run them against this installation.

## Read-only operator checks

```bash
lab=$HOME/.local/bin/foundry-lab
"$lab" doctor --json && "$lab" status --json && "$lab" jobs --json
"$lab" diagnose --latest --json
"$lab" verify --json
```

The dashboard is optional. The owner client speaks directly to the existing loopback controller. Worker operations use a new isolated Python process per local verb. The journal, tracker and gate remain separate. Manual qualification needs neither model. A turn needs the selected client, and alternating mode needs both. Two turns with one provider remain two reviews by that provider.

## Migration and qualification

From this directory on the desktop, run `bash stage-test` before `python3 -B migrate.py upgrade`. The stage uses a private namespace, a copied state directory and read-only build receipts. It runs the controller twice and then uses a synthetic guest and unavailable model clients. It needs a paused, idle installation with a failed qualification in the current series. After installation use `bash stage-test BACKUP/original` and `python3 -B migrate.py refresh BACKUP` with the initial backup. The launcher and unit remain in place. The migration saves the journal via SQLite backup and copies the private mirror before switching the application. It rehearses rollback before new work. Keep backups private. For a refresh rollback, run `python3 -B migrate.py rollback REFRESH_BACKUP` while paused. It swaps only application files. The original rollback refuses changed job history and requires restored legacy units. Never replace newer state with backup data.

`bash qualify-once` runs one real qualification and restores the pause. This starts disposable KVM guests using existing images. Inspect its printed evidence directory. `wait --job ID --timeout 180 --json` returns 0 for a verified current pass, 1 for failure, 2 for blocked or cancelled, 3 for timeout and 4 for unavailable or invalid evidence. Read `evidence --job ID --json` and `report --job ID --json` even on failure. Never repeat a submit on a lost response without reconciling the queue. `diagnose --latest` finds the latest failed qualification within this series even after a pass. Raw logs and packets are private and untrusted.

On December 20 the first live sweep preserved seven interleaved final rounds and one diagnostic retry. No slots were credited. The follow-up used the same kernel images with the original startup delay and Euler drain, plus a separately built guest init that drains stdout before reboot. The stock init was a Debian build and did not reproduce byte-for-byte with the local compiler. The new probe records both identities. The follow-up passed four slots without retry. This does not prove the cause of the older missing Euler value. Promotion stays on HOLD.

This branch does not supply a clean installer from an empty home, a system service uninstaller or a new release of the historic generators. Keep the two user units and system bridge distinct. Verify ownership before any service removal. No host kernel changes.
