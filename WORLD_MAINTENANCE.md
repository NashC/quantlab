# Worldwide archive maintenance on the Mac

The [maintenance worker](src/quantlab/world_monitor.py) reads the original SQLite archive for the December 13, 2026 vintage. It never dispatches a request, changes a reservation or starts a backup. The [daily downloader](HISTORIAN.md) and [encrypted backups](collector/backup/README.md) keep their own schedules. The analysis database and status are private, rebuildable files outside Git.

## Inspect the last run

```sh
app="$HOME/Library/Application Support/QuantLab"
release="$app/WorldMaintenance-v1"
"$release/venv/bin/python" -I -B "$release/quantlab/world_monitor.py" --status
launchctl print "gui/$(id -u)/local.quantlab.world-maintenance"
```

The status file is `Market/Historian/maintenance/status.json` under the app folder. The status command exits 2 for an issue or a report at least 100 minutes old. A missing report or a command error needs investigation. Look in `WorldMaintenance-v1/errors.log` if the job failed to start. A sleeping or logged-out Mac can miss runs and cannot submit notifications while asleep.

- **Acquisition.** Check the current UTC checkpoint, state, in-flight count, deferrals and requested endpoints. The difference between the local limit and requested count gives local headroom. Only the Pi can determine the actual shared budget. A protected quota stop can leave local headroom. The queue counts known history endpoints and pending directories separately. New directories can add more work.
- **Database.** At minute 50 of every hour, the agent attempts up to 9,000 new receipts in bounded transactions, including [screening](WORLD_SCREEN.md). It preserves the 50 GiB free-space floor, the restore allowance and the database growth margin. A partial run resumes from its last committed batch. The queue refers to the loaded prefix. Check `pending_at_finish` for newer receipts. Close other DuckDB sessions to allow writes.
- **Verification.** Read the top-level `verification` field. The nested database summary describes the incremental refresh alone. During collection or catch-up the status is `acquiring`. After collection stops, `awaiting_backup` means a backup check predates the last receipt. The worker defers starting an audit during the final UTC hour before the next collection day. A new prefix requires a full [restore and quota reconciliation](collector/backup/audit_world.py) and an independent replay of every DuckDB row and finding. The restored snapshot IDs, reservation total across archives and matching prefix digest go into `last_verified`. A prior success can cover the same prefix after the ordinary refresh checks. Inspect its timestamp and digest. It cannot cover a newer prefix.
- **Failures.** The scheduled job requests a local macOS notification for new issues and retries failed submissions. A continuing issue is suppressed after submission until it clears. Check `issues`, `stage`, `error` and `notification_failed`. A stopped or stale downloader, low disk space, failed replay, backup lag or excessive backlog needs review. Routine quota stops and individual instrument flags are silent. No notification is sent to another person.

## Install or pause

From the checkout, use the existing HistoryTools interpreter and cached locked dependencies. Staging creates a separate private Python environment and runs one local refresh. Activation refuses to overwrite an existing plist. Repeated manual runs should use the installed worker instead of reinstalling. Do not run the foreground database follower alongside the agent.

```sh
/bin/sh collector/install-world-monitor-mac.sh --stage
/bin/sh collector/install-world-monitor-mac.sh --activate
```

For one immediate run use the status command without `--status`. The manual invocation makes no notification. Concurrent attempts are excluded by a private lock. The worker cannot fix a failed restore or override an edited database. Investigate the original archive and [replay or rebuild](WORLD_DATABASE.md) before continuing.

To pause until login, run `launchctl bootout "gui/$(id -u)/local.quantlab.world-maintenance"`. To keep it paused, also move its plist out of `~/Library/LaunchAgents`. Preserve the release, original archive, downloader and backup jobs. The maintenance job can continue after acquisition ends and has no ability to extend the subscription.
