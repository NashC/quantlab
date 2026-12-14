# Worldwide archive maintenance on the Mac

The [maintenance worker](src/quantlab/world_monitor.py) reads the original SQLite archive for the December 13, 2026 vintage. It never dispatches a request, changes a reservation or starts a backup. The [daily downloader](HISTORIAN.md) and [encrypted backups](collector/backup/README.md) keep their own schedules. The analysis database and status are private, rebuildable files outside Git.

## Inspect the last run

```sh
app="$HOME/Library/Application Support/QuantLab"
release="$app/WorldMaintenance-v4"
"$release/venv/bin/python" -I -B "$release/quantlab/world_monitor.py" --status
launchctl print "gui/$(id -u)/local.quantlab.world-maintenance"
```

The status file is `Market/Historian/maintenance/status.json` under the app folder. The status command exits 2 for an issue or a report at least 100 minutes old. A missing report or a command error needs investigation. Look in `WorldMaintenance-v4/errors.log` if the job failed to start. A sleeping or logged-out Mac can miss runs and cannot submit notifications while asleep.

- **Acquisition.** Check the current UTC checkpoint, state, in-flight count, deferrals and requested endpoints. The difference between the local limit and requested count gives local headroom. Only the Pi can determine the actual shared budget. A protected quota stop can leave local headroom. The queue counts known history endpoints and pending directories separately. New directories can add more work.
- **Database.** At minute 50 of every hour, the agent attempts up to 9,000 new receipts in bounded transactions, including [screening](WORLD_SCREEN.md). It preserves the 50 GiB free-space floor, the restore allowance and the database growth margin. A partial run resumes from its last committed batch. The queue refers to the loaded prefix. Check `pending_at_finish` for newer receipts. Close other DuckDB sessions to allow writes.
- **Database replay.** The first refresh independently decodes every loaded receipt and compares all typed rows and screen findings. On later runs the worker checks the saved status digest, the full compressed source prefix, the schema, row accounting and table checksums before reuse. A matching checkpoint lets it independently replay just the new receipts and rescreen every affected address, including earlier histories affected by new directories. A missing or mismatched checkpoint requires a full replay. An integrity failure stops the run.
- **Batch quality.** After replay, the worker reads the projection and saves `maintenance/batch-quality.json.gz` atomically. On an unchanged checkpoint it reuses diagnostics and refreshes the source lag. The `batch_quality` status identifies the saved checkpoint and reports comparison resets for a corrupt snapshot or report-format upgrade. If receipt histories conflict, maintenance reports batch quality as unavailable and retains the previous snapshot for inspection. A report failure leaves the current restore results available. Use `--read-snapshot` to inspect the last saved copy. [Batch report command](WORLD_SCREEN.md#batch-quality-report)
- **Acquisition window.** The worker refreshes `acquisition-window-YYYY-MM-DD.json` for the current UTC day. Read new saved endpoints and completed histories alongside local request counts, archive-linked reservation units and restored coverage. The first window also reports each sample venue's expected, saved, replayed and restored endpoints. A missing or invalid storage baseline leaves growth unknown while current intake counts remain available. [Acquisition forecast](HISTORIAN_FORECAST.md#daily-window-report)
- **Cleaning preview.** After verified quality publication, the worker saves `trading-date-preview.json.gz`. It reuses a preview for the same checkpoint and reviewed rules. A newer run records added, removed and revised proposals, new or changed unresolved boundary counts and changed rule skips. The file contains proposed exclusions for a derived venue trading input. [Preview command](WORLD_BATCH_AUDIT.md#batch-preview)
- **New venues.** The worker preserves `venue-coverage-baseline.json.gz` at the first verified projection and compares later receipts against it. The latest `venue-coverage.json.gz` accounts for complete and partial histories, unknown calendar coverage and action dates by non-US market and venue. `venue-coverage-first.json.gz` preserves the first verified projection with non-US history receipts, even when those histories are partial. `waiting_for_new_receipts` and `no_new_non_us_histories` are expected when the evidence has yet to arrive. [Standalone check](WORLD_SCREEN.md#new-venue-coverage)
- **Backup and quota verification.** Read the top-level `verification` for restore coverage. The nested database's `verified` flag only covers its projection. During collection or catch-up the top-level status is `acquiring`. After collection stops, `awaiting_backup` means a backup check predates the last receipt. The worker defers starting an audit during the final UTC hour before the next collection day. It rechecks the acquisition window after long imports. A changed prefix or snapshot ID requires fresh [restore and quota reconciliation](collector/backup/audit_world.py). Previously audited source rows can skip repeated decoding only after the old fingerprint is checked. The manifest, SQLite integrity, directory data, reservations and response digest are still checked. Inspect the exact snapshots, digest, time and reservation count under `last_verified`.
- **Failures.** The scheduled job requests a local macOS notification for new issues and retries failed submissions. A continuing issue is suppressed after submission until it clears. Check `issues`, `stage`, `error` and `notification_failed`. A stopped or stale downloader, low disk space, failed replay, backup lag or excessive backlog needs review. Routine quota stops and individual instrument flags are silent. No notification is sent to another person.

## Install or pause

Use a release checkout, the existing HistoryTools interpreter, and cached locked dependencies. Staging creates and checks a separate private Python environment. For an existing version 1 through 3 job, use `--upgrade` while maintenance is idle. The upgrade retains the previous release and plist and restores the previous job if the new one fails to load. For a fresh installation use `--activate`.

```sh
/bin/sh collector/install-world-monitor-mac.sh --stage
/bin/sh collector/install-world-monitor-mac.sh --upgrade
```

Check the next run for `batch_quality` and compare its checkpoint with `database.projection_key`. For an immediate local refresh use the status command without `--status`. The manual invocation makes no notification. Concurrent attempts are excluded by a private lock. The worker cannot fix a failed restore or override an edited database. Investigate the original archive and [replay or rebuild](WORLD_DATABASE.md) before continuing.

To pause until login, run `launchctl bootout "gui/$(id -u)/local.quantlab.world-maintenance"`. To keep it paused, also move its plist out of `~/Library/LaunchAgents`. Preserve the release, original archive, downloader and backup jobs. The maintenance job can continue after acquisition ends and has no ability to extend the subscription.

## Cost and limits

Check `replay` for `full`, `incremental` or `unchanged`, and `database.replayed_responses` for the number of receipts independently decoded this run. The full verification command in [the database guide](WORLD_DATABASE.md) always replays the entire loaded prefix. The status digest and table checksums detect accidental changes. Neither protects against an attacker who can rewrite local evidence.

On December 13, a temporary rehearsal replayed 150 new receipts on top of 145. Its projection key matched a separate full replay of all 295, including 42,990 price rows and one incomplete address. On the main 8,784-receipt archive, the foreground full check took about 89 seconds and the unchanged check took under one second. Background scheduling can be slower. Hashing, row reconciliation and disk demand still grow with archive size. The trial does not establish throughput at worldwide scale.
