# QuantLab encrypted backups

The Mac runs `local.quantlab.backup` at login and at minute 35 of every hour. Missed
calendar events coalesce on wake. The job needs a logged-in Mac, its unlocked login
Keychain, and SSH access to pi5.local. When the Pi is unreachable the next run
tries again. Collection on the Pi runs independently. No cloud storage is involved.

| Originals | Encrypted Restic repository | Keychain service, account restic |
|---|---|---|
| Pi calls, quota checkpoint, weekly, daily and rotating action receipts, daily index, activation, calendar, scripts, versions and collector units | Mac `~/Library/Application Support/QuantLab/Backup/collector.restic` | `quantlab.backup.collector` |
| Mac `~/.quantlab` and `~/..quantlab-trend-v1-2016-2025`, including the recovery bundle, uv.lock, prior, receipts and journal | Pi `/home/nash/.quantlab-vault/research` | `quantlab.backup.research` |

**Save both recovery passwords separately.** Use Keychain Access on the Mac, search the
login keychain for each service above, open the item and authenticate to show the
password. Store it in a secure password manager accessible after losing the Mac or
in a protected offline record. Keep the passwords away from the repositories, Git,
shell history, chat and synced project folders. Without the research password, losing
the Mac can make the Pi's copy unusable. The collector password and its encrypted
repository reside on the same Mac. These are two device copies in one location.
Neither repository is immutable. No automatic forgetting or pruning is configured.

## Reference data upgrade

After the existing backup and market agents work, install the [reference checks](../../REFERENCE.md#scheduled-checks-and-encrypted-recovery) from a clean, trusted checkout with the locked research packages already cached. Run from the repository root between backup runs.

```sh
sh collector/backup/install-references.sh
base="$HOME/Library/Application Support/QuantLab"
/opt/homebrew/bin/python3.13 -I -B "$base/Backup/bin/backup.py" --verify
/opt/homebrew/bin/python3.13 -I -B "$base/Backup/bin/alerts.py"
"$base/MarketTools/venv/bin/python" -I -B "$base/MarketTools/market/refresh.py"
```

The installer saves previous files in a private rollback directory and selects an isolated release with `Backup/references.enabled`. The existing jobs keep their schedules. The backup lock serializes collection and backup. New receipts and content-addressed history objects join the protected inventory. The research vault stays encrypted on the Pi. Never execute a dependency or program from the restored archive. Monitor failures are reported separately so a network or parser error does not cancel the encrypted backup.

Inspect `research.references` in `Backup/status.json`. Its snapshot must match the research checkpoint. Manual imports have no automated renewal. Both pages and the alerts job check the release, snapshot, restore time, receipt hashes and report against the local research checkpoint. Alerts notify on a changed review incident or a failed check. To pause the reference job between runs, rename `Backup/references.enabled` to `Backup/references.paused`. Reverse that rename to resume. An unexpected missing marker on an installed system raises an alert. To roll back the software, restore the saved files to their matching paths under QuantLab, including the previous marker if present. Leave the repositories, checkpoints and archived inputs intact. Re-run verification before resuming.

## Operation

The socket permits the nash account on the Pi to request a fixed tar stream under
a shared nonblocking lock. It has no TCP listener or command input. Its systemd unit
cannot access the host credential store. The Mac checks file types, paths, pinned
calendar, version hashes and the offline verifier from the local installation.
It checks the call sequence for each UTC day. A completed week requires at least
six reservations, a primary day fourteen and a [rotating action pair](../README.md#rotating-action-supplement)
two. The supplemental receipt links to the daily price file and its original timestamp.
The Mac replays both responses and revisions after restore. Older snapshots without
the action deployment remain readable. It refuses a busy research run and passes Restic an
explicit list of inspected files. The research archive covers regular files. Empty
directories and metadata-only changes do not cause a new snapshot.
The export includes no systemd credential, API key, SSH key or host encryption key.
Keep secrets out of both research roots. The job rejects symlinks and several common
credential names but cannot recognize arbitrary secrets. The frozen source and lock
come from the private recovery bundle. Unrelated folders and open development
checkouts are outside these backups.

For changed data the job restores the exact snapshot ID returned by the successful
upload. It compares file SHA-256 hashes with the originals and rechecks the live
research files before recording success. An interrupted run can leave a private
`.pending` file. On retry, the job reuses an acknowledged snapshot only if the ID,
repository tag and source digest match. The restore must still pass. Partial uploads
can remain in Restic. Do not select a snapshot solely by date or tag.

Unchanged sources reuse the verified snapshot. Both jobs check the snapshot's
digest tag and a local checksum of the verification summary before reuse. A missing or
damaged checksum triggers another restore from the recorded ID. If the research source
also changed, the job reconstructs the protected file inventory from the prior encrypted
snapshot before admitting new files. It stops if a protected file disappeared or changed.
Future restore or full-read timestamps trigger a new check. A conflicting
history, regressed confirmed reservation count or shortened cooldown without a new
reservation stops the backup. Preserve the vault and checkpoint for investigation. Every seven days each vault gets
another restore and a full Restic data read. The job checks that all snapshot IDs
recorded as verified are still present on each successful inventory check.
A missing checkpoint with existing snapshots and no pending upload blocks automatic
initialization. Preserve the checkpoint and pending files for investigation. Do
not reset a vault to work around missing history. If the Mac is lost, follow the
manual recovery procedure below and reconcile the authority records before
re-establishing backups.

Research protection version 2 includes history snapshot and inventory manifests,
EODHD batch plans, response checkpoints, published delivery JSON and hashed
action correction receipts. Completed `history/inception-*`, `history/direction-review-*`,
`history/independent-closes-*` and `history/etf-qualification-*` folders with a
`SHA256SUMS` file also protect their direct files. Save revisions separately.
Locks, Finder metadata and temporary delivery paths stay outside this protection.
On upgrade the job verifies the previous snapshot before accepting new files if
the source digest changed. An unchanged archive gets a fresh restore of its
recorded ID. Use the [historical audit](../../EODHD_HISTORY.md#reconcile-completed-batches-with-the-backups)
after backup to reconcile the two verified inventories with the live receipts.

The job writes private status with UTC timestamps. Each checkpoint contains the
latest verified snapshot and last full read. On the Mac run the following.

```sh
base="$HOME/Library/Application Support/QuantLab/Backup"
cat "$base/status.json"
launchctl print "gui/$(id -u)/local.quantlab.backup"
# Force a full read and restore of both repositories
/opt/homebrew/bin/python3.13 -I -B "$base/bin/backup.py" --verify
```

Investigate a missing entry, a false `ok` field, a persistent `pending` entry, a stale
timestamp or a nonzero exit. If one job fails, its status shows the previous
`last_verified` ID when available. The other job still runs. `checked_all` records
the last full data read. The collector's `through` field records the last completed
week. After the Sunday 18:05 New York audit, `overdue` flags a missing collection
even when an older archive was backed up successfully. Check the Pi journal and
the [collector recovery instructions](../README.md) if this happens.

Mac free space below 5 GiB adds a status warning. Keep at least 1 GiB plus space
for a full isolated restore. The Pi export limit is 512 MiB. The temporary restore
directory is private and automatically removed
on normal exit. A hard crash may leave a check-* directory in the backup folder.
Treat it as sensitive. To pause, run
`launchctl bootout "gui/$(id -u)/local.quantlab.backup"` and move its plist out of
LaunchAgents for a persistent pause. To resume run the installer below.

## Daily coverage and revisions

The [daily upgrade](../README.md#upgrade-an-existing-weekly-installation) expands
the export while retaining support for old weekly snapshots. The Mac uses its own
verifier to replay the Pi export and the Restic restore. It checks the index, all
completed response hashes, row counts, session dates, reservation times and revision
details. Archived source files serve as hash evidence only. The checkpoint protects
previous daily directories, files and the activation date against disappearance or
changes. The mutable quota checkpoint is validated against the reservations.
Failed attempts remain evidence. A successful backup can contain a failed collection.

The verifier reads each UTC day's slots in numeric order, starting at `00`.
The 200-slot paid policy ends at `199` and the 500-slot policy ends at `499`.
Paid reservations include the local limit and subscription dates that
applied when the request was made. The verified collector checkpoint indexes
these terms by UTC day so the offline historical audit can reproduce the exact
reservation hashes after expiry. The original free and one-time allowance records
retain their own replay rules. Update both Mac verifiers (Backup and MarketTools)
before enabling a paid policy on the Pi.

Read `collector.daily` in the Mac's `status.json`. Each successful export check
recomputes coverage from the activation date, including checks that reuse a snapshot.

| Status | Meaning |
|---|---|
| WAITING | No session due yet. |
| CLEAR | Latest expected observation verified without review flags. |
| REVIEW | Check the flagged files in the daily receipt for revisions or action issues. |
| FAILED or INCOMPLETE | The latest attempt failed or stopped mid-run. Inspect the service journal. |
| MISSED | A session lacks a receipt at the 18:35 New York check. A late capture can still arrive before 23:50 UTC. |

Historical dates remain in the summary after recovery. The alert job checks both
service and timer pairs, sends a grouped notice for new historical gaps or review
flags, and reports active failures until resolved. A daily analyzer error appears
as `ok=false` inside the daily entry. These checks cover EODHD revisions and
availability. Cross-provider comparisons remain weekly and limited to SPY and BIL.

## Data quality

After each successful collector backup check, the Mac runs `quality.py` before backing up research.
New weeks, updated comparison data or changed monitor code trigger a restore of the verified collector
snapshot by ID and offline verification. Unchanged runs check cached report hashes. A Mac that missed
several collections checks each new receipt. Analysis failures raise separate alerts and leave the vault
outcomes intact. No extra market data requests occur.

Read `~/Library/Application Support/QuantLab/Backup/quality.json` for coverage, findings and report names.
Dated reports in `~/.quantlab/providers/eodhd/quality/` enter the encrypted research backup. Each records
its receipt, reference and code hashes, raw difference dates, adjusted return comparisons, action checks,
liquidity screens and eligible weekly decision comparisons. No check changes a feed or a paper commitment.

| Status | Interpretation |
|---|---|
| CLEAR | No alert condition. Check coverage and raw differences before relying on comparability. |
| REVIEW | Includes revisions, cross-feed volume gaps above 1%, cash differences above $0.000001, missing distributions, an older reference or insufficient weekly comparisons. One notice per review incident. |
| INVESTIGATE | Includes a close difference, return or adjustment factor gap above 1 bp, ex-date mismatch, split, insufficient prior overlap, changed eligible target or changed liquidity warning. |

The 1% threshold only filters cross-provider volume notices. All Pi raw revisions remain reportable.
Split events suspend volume and factor checks for the affected series pending unit review.
Liquidity uses a $10,000 leg and 0.1% of trailing 20-session median dollar volume. Signal checks
use the strict inclusive 200-session SPY mean on the last common eligible sessions of each week.
After successful submission of a routine notice, `alerts.py --report` remains operationally healthy.
Material discrepancies, check failures and notification delivery errors stay visible.

### Refreshing the primary comparison

Restore the initial 2026 `reference.json` and its verified `reference.sha256` together under
`~/.quantlab/providers/eodhd/`. On first installation verify the hash against the private
qualification receipt before recording the pin. Missing or altered inputs trigger a check failure.

After a paper observation, run this from the Sprint 3 checkout with the locked test environment
and completed observation ID. It verifies the journal pointer, hashes and input snapshot before
publishing a separate reference. It excludes pre-2026 rows and decisions. Paper references contain
sampled distributions only. The command rejects historical runs and misses.

```sh
QL_HOME="$HOME/.quantlab" PYTHONPATH=src "$UV_PROJECT_ENVIRONMENT/bin/python" -B -m collector.paper_reference --run "$PAPER_RUN_ID"
```

The next successful collector backup check uses the latest reference. Until refreshed, sessions
after the primary endpoint remain visibly unchecked. Earlier report files stay intact.

## Failure notifications

The independent Mac LaunchAgent `local.quantlab.alerts` runs at login and at
minutes 10 and 40 each hour. It reads the Mac backup status and asks systemd
on the Pi for the collector service result and timer state over the same pinned
SSH connection. It needs no sudo, Keychain read, market data or paid API calls.
The monitor never starts or retries a collection. It reports the following
conditions through macOS Notification Center.

- A failed Pi service, unavailable Pi status, or disabled or unhealthy timer.
  A successful oneshot normally remains inactive.
- A failed quality check, a new data review or a material discrepancy.
- A missing weekly receipt in a successful export checked from Saturday 09:30
  New York time onward, or a Sunday overdue flag. A missing receipt at this
  early check can still arrive before the Sunday cutoff.
- A failed collector or research backup, including a failed restore or full read.
  A missing Mac job, unreadable status, pending job over 45 minutes or last check
  over 100 minutes old also triggers an alert.

After daily activation the monitor also checks the export socket and compares
the Pi's collector scripts, exchange calendar, timers, services and exporter files
with the installed Mac release. Unexpected systemd overrides or a pending daemon
reload trigger a deployment notice. Keep both installations on the same release.
An in-progress backup retains prior active collection failures until the job finishes.

The deployment probe checks that the timers are running or waiting with a next
trigger. It checks the paths loaded by systemd, including a representative instance
of the export template without starting it. It warns if network time is unsynchronized,
the Pi and Mac clocks differ by over a minute or either Pi filesystem containing
state or backups has less than 5 GiB available. The Pi collector itself requires
5 GiB of free space.

The Mac alert job independently rebuilds daily coverage at the original export
time from the checksummed collector checkpoint. A different snapshot, damaged
checkpoint or inconsistent summary raises a daily quality alert. An unavailable
check cannot clear an active missed, failed or interrupted session. After
installation of the [market layer](../../market/README.md), the monitor also
checks its LaunchAgent outcome and checks the generated pages for missing,
empty or stale output. Page ages over 100 minutes trigger a warning.

The monitor rechecks connectivity and stale status once after 30 seconds to allow
wake-up. New issues are grouped. Each ongoing issue gets at most one successful
submission per 24 hours. A cleared issue can alert again on recurrence. Submission
errors are retried on the next check. macOS can still hide banners under Focus or
notification settings. Allow notifications for Script Editor if prompted.
Read `status.json` for backup details and follow the [Pi instructions](../README.md)
for collection failures. An unreachable Pi means the monitor cannot confirm its state.

```sh
base="$HOME/Library/Application Support/QuantLab/Backup"
launchctl print "gui/$(id -u)/local.quantlab.alerts"
/opt/homebrew/bin/python3.13 -I -B "$base/bin/alerts.py" --report
# Send one test banner without changing incident state
/opt/homebrew/bin/python3.13 -I -B "$base/bin/alerts.py" --test
```

A separate device-only Codex check named **Check QuantLab collection and backup
alerts** runs daily at 10:50 local time in the setup chat. It reads the sanitized
`--report` summary of `alerts.json` and treats active issues, notification command
errors and missing or stale monitor state (over 75 minutes) as failures. The shell
installer does not recreate this Codex schedule on another Mac. Both channels depend
on this Mac being awake and logged in. The daily check also requires Codex to run.
Neither can provide immediate coverage during a Mac outage.

To add or refresh only the monitor on an existing installation run
`sh install-mac.sh --alerts-only` from this directory. If deliberately pausing
backups, also unload `local.quantlab.alerts` with launchctl as above and pause
the daily check in Codex Scheduled. Re-enable both when resuming.

<a id="restore-and-replay-a-general-study"></a>

## Restore and replay a study

Version 3 also protects final `history/research/<sha256>` release, registration and result receipts. Their referenced files under `history/objects` remain protected. See [the upgrade record](../../P15_OPERATIONS.md) for the isolated rollback rehearsal and live restore evidence.

Before scoring, preserve the clean study commit and lockfile in the private recovery archive. Store a verified Git bundle under a new `~/.quantlab/recovery/` directory and record the commit, lockfile hash, Python version and environment recorded by the runner. The frozen experiment's original bundle records its own revision. For the Treasury study, keep the original issuer manifest and all documents it names in an evidence folder under `~/.quantlab` so the research backup includes them.

After the study enters a successful research backup, use its original clean checkout and locked research environment. Set `STUDY` to the full result receipt ID. From the repository root, run between scheduled backups and keep the output private. This command verifies [general research](../../RESEARCH.md#register-and-run).

```sh
umask 077
base="$HOME/Library/Application Support/QuantLab"
work=$(mktemp -d "$base/study-restore.XXXXXXXX") || exit 1
uv run --locked --offline python -I -B collector/backup/audit_research.py \
  "${STUDY:?}" > "$work/report.json"
```

For the [Treasury substitution study](../../MARKET_STUDY.md#execute-and-verify), pass the original evidence folder's path relative to the backed-up archive. Use a fresh report filename.

```sh
uv run --locked --offline python -I -B collector/backup/audit_research.py \
  "${STUDY:?}" --treasury-events "${ISSUER_ARCHIVE_PATH:?}" > "$work/treasury-report.json"
```

The [audit](audit_research.py) requires version 3, a successful matching checkpoint and unchanged protected originals. It restores the selected snapshot from the Pi to temporary private storage, compares the full file inventory and verifies the study with trusted checkout code. General research replays both price paths. Treasury confirmation uses the issuer evidence in the restore and cross-checks all eight ledgers and the decision. The audit rechecks the originals and checkpoint at the end. The audit estimates space from the selected snapshot and reserves an additional 1 GiB. New files added since that backup can stay in the live archive. A concurrent checkpoint update requires another check. Investigate any missing or changed original before continuing.

`restore=VERIFIED` records an exact recovery. For general research, the original `study_status` survives replay, including `REVIEW`. This check cannot approve, register or run a new study.

## Recover without altering live state

Record the verified snapshot IDs from the checkpoint files when available.
The `snapshot` field in each successful checkpoint is the most recently verified
ID. The `verified_ids` list is a set sorted by ID, without time ordering. Use
an empty private directory on a trusted encrypted disk with adequate space. If the
Mac was lost, regain authorized access to the Pi and verify its SSH host key first.
Restic can also read the research repository locally on the Pi at the path in the table.
Use the saved password at the Restic prompt. Avoid supplying passwords as arguments.

```sh
umask 077
restore=$(mktemp -d "$HOME/quantlab-restore.XXXXXXXX")
repo='sftp:nash@pi5.local:/home/nash/.quantlab-vault/research'
restic -r "$repo" snapshots
restic -r "$repo" check --read-data
# Set RESEARCH_ID to a verified snapshot ID before running
restic -r "$repo" restore "${RESEARCH_ID:?}" --target "$restore/research" --verify
```

The two research roots appear under `research/Users/nash/`. Both names start
with a dot, so use `ls -la` to locate them. Reconcile freeze, claim,
journal, code bundle, lockfile and all run hashes before using a copy for replay.
A recovered archive never grants permission for a fresh release. If consumption is
uncertain, stop at replay. Follow the [evaluation protocol](../../PROTOCOL.md) for
a separate clean-checkout replay.

For collector recovery use the local repository and a new private restore directory.

```sh
umask 077
restore=$(mktemp -d "$HOME/quantlab-restore.XXXXXXXX")
base="$HOME/Library/Application Support/QuantLab/Backup"
repo="$base/collector.restic"
restic -r "$repo" snapshots
restic -r "$repo" check --read-data
restic -r "$repo" restore "${COLLECTOR_ID:?}" --target "$restore" --verify
/opt/homebrew/bin/python3.13 -I -B - "$base/bin" "$restore" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import backup
root = Path(sys.argv[2])
daily = {}
_, week = backup.inspect_export((root / "collector.tar").read_bytes(), root / "verified", daily=daily)
print("Weekly through", week, "daily replay", daily)
PY
```

Compare the reported date with your latest collection record. Keep calls, weeks, days, daily-index,
daily-start.txt and .quota.json together. Preserve the versioned code and calendar. Reprovision the API credential
separately on replacement hardware. Do not overwrite a running collector.
The export excludes the live `subscription.json`. A replacement Pi defaults to
the free cap until a current paid term is configured separately.

## Installation on this pair of devices

From this directory on the Pi with the collector already working, install the socket
and prepare the research destination as nash.

```sh
install -d -m 700 "$HOME/.quantlab-vault"
sudo install -o root -g root -m 644 quantlab-export.socket quantlab-export@.service /etc/systemd/system/
sudo systemd-analyze verify /etc/systemd/system/quantlab-export.socket /etc/systemd/system/quantlab-export@.service
sudo systemctl daemon-reload
sudo systemctl enable --now quantlab-export.socket
```

On the Mac use Homebrew Restic and Python 3.13. Confirm a pinned SSH connection in
batch mode to the intended Pi. Run these commands from this directory. Use the init
lines **only once for brand new repositories**. For existing vaults preserve the
Keychain items and checkpoints. To upgrade an existing installation between jobs,
run only `sh install-mac.sh` and recheck status. If only the Python code changed
and the agent is already loaded, `sh install-mac.sh --stage` updates the files.
Run the full verification command before starting another scheduled job.

```sh
/opt/homebrew/bin/python3.13 -B -m unittest discover
sh install-mac.sh --stage
program="$HOME/Library/Application Support/QuantLab/Backup/bin/backup.py"
/opt/homebrew/bin/python3.13 -I -B "$program" --init collector
/opt/homebrew/bin/python3.13 -I -B "$program" --init research
/opt/homebrew/bin/python3.13 -I -B "$program" --verify
sh install-mac.sh
```

The monitor tracks primary and rotating-action review dates separately. A later action flag on the same day gets its own notification even if the primary receipt has already generated one. The action summary must match the restored receipt inventory, activation marker, expected symbol rotation, next symbol and allowed per-symbol flags. Missing evidence produces an unavailable quality check. Historical exports predating activation remain readable.

### Catch up after a long backup

The worldwide downloader requires both vaults to have passed since the latest
hourly :35 boundary. A Mac wake or slow restore can leave the collector checked
before that boundary and research checked after it. For example, on December
16 the collector passed at 16:13:23 UTC and research at 16:50:45 UTC. Both
were successful, yet the collector was stale for the 16:35 gate.

After both jobs succeed, the backup agent checks that boundary before releasing
its existing exclusive lock. If either check predates it, the agent makes one
additional normal pass over both vaults, including all inventory and restore
rules. A forced verification still runs in full on the initial pass. A failure,
pending check or overdue collector never qualifies for catch-up. If another boundary passes
during catch-up, the downloader still waits for fresh evidence. For worldwide
installations the research job holds the shared archive lock throughout its
snapshot and restore checks. A busy writer causes a failed check without
interrupting acquisition. The hourly schedule stays unchanged.

### Verify an interrupted history group while the Mac keeps collecting

For the first UTC day after a stopped history group, wait for both hourly
backups to cover the retried jobs. From the repository root, run this
example with the research environment on the Mac.

```sh
PYTHONPATH=src .venv/bin/python -B collector/backup/audit_world_recovery.py 2026-12-17
```

This check is for an ordered restart with a missing tail followed by complete
history groups. A later partial group is allowed only at a documented
terminal paid transport stop. Match its full reservation, exact failure
position and saved count. Unsaved units never count as recovered receipts.
It requires the previous and current daily checkpoints. It
restores both encrypted snapshots into a private temporary directory, validates
the collector export and research manifest, matches the newly saved groups
against distinct ledger slots, and compares the restored prefix to the live
archive. It updates a disposable copy of the projection and independently
replays every row. Leave room for the restore and copy above the usual floor.

Only the reported prefix is covered. Newer receipts, unexplained partial deliveries,
reordered jobs, standalone requests and missing checkpoint evidence require
separate reconciliation. If either backup is pending or replaced, the live projection changes
during copying, or the projection has already advanced past the restored
prefix, wait for a matching backup pair. The check never certifies a later
prefix or changes the maintenance record, acquisition queue or research grades.

## Verify a P19 strategy result

Use the [P19 encrypted recovery check](../../P19_STRATEGIES.md#verify-encrypted-recovery) to replay the strategy receipt, its frozen plan and the protected P18 inputs from a single verified research snapshot. The check reads the existing vault and leaves backup and acquisition schedules unchanged.

## Verify a P20 robustness comparison

Use the [P20 encrypted recovery check](../../P20_ROBUSTNESS.md#verify-encrypted-recovery) with the comparison result digest. The `--robustness` option checks both strategies, the comparison and the shared P18 inputs together in the same snapshot.

## Verify retained P21 rehearsals

Use [P21 recovery](../../P21_OBSERVATION.md#recover-both-exercises-from-the-retained-research-backup) with both original result digests. Preparation adds the six immutable rehearsal documents to the existing recovery tree. Restore requires a single verified research snapshot covering both rules and never consults the original rehearsal directories. The disposable local rehearsal drill remains available separately.

## Verify a P22 forecast result

Use the [P22 encrypted recovery check](../../P22_FORECAST.md#verify-encrypted-recovery) with the original forecast result SHA-256. The `--forecast` option replays P22, P20 and both historical strategy trials from a single research snapshot and verifies the P18 inputs. No live library files are substituted.

## Verify a P23 diagnostic result

Use the [P23 encrypted recovery check](../../P23_DIAGNOSTICS.md#verify-encrypted-recovery) with `--diagnostics`. The verifier requires all five plan and result pairs in the same snapshot as the protected P18 inputs. Supply `--saved-report-sha256` to authenticate the archived dashboard as well as regenerating it.

## Verify the P24 ETF comparison

Use the [P24 recovery check](../../P24_TRANSFER.md#verify-encrypted-recovery) with `--transfer` and the original result digest. It requires the P22 chain and all three P18 bundles together. The P23 result is outside this dependency chain. Supply `--saved-report-sha256` to check the archived page independently of the new rendering.

## Verify the P25 fixed allocations

Use the [P25 recovery check](../../P25_ALLOCATIONS.md#verify-encrypted-recovery) with `--allocations` and the original result digest. One verified research snapshot must contain both P25 receipts and the complete P24 chain. Supply `--saved-report-sha256` to authenticate the archived HTML alongside the 96 ledger hashes and eight comparison digests.

## Verify a P26 annual allocation result

The [P26 recovery check](../../P26_ANNUAL.md#verify-encrypted-recovery) takes `--annual` and the original result digest. Include `--saved-report-sha256` to check the archived dashboard separately. It requires the complete P25 chain and checks the 24 January decisions and 32 accounts.

## Verify P27 diversified portfolios

Use the [P27 recovery check](../../P27_MULTI.md#verify-encrypted-recovery) with `--multi`. The two receipts and three-file ETF pin must be in a single verified snapshot. Use the saved report digest to verify the archived HTML too.

## Verify the P28 equity comparison

Use the [equity recovery check](../../P28_EQUITY.md#verify-encrypted-recovery) with `--equity` to replay the 24 accounts, both P27 and P28 receipts and their shared ETF pin from one encrypted snapshot.
