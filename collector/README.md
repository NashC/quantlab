# Weekly EODHD archive on the Pi

This standalone collector saves private SPY.US and BIL.US observations for secondary feed review.
Each Saturday at 09:00 America/New_York it requests daily bars, dividends and splits for both funds.
Sunday at 18:05 it checks the outcome and records a miss after the 18:00 cutoff. The persistent
timer can also wake the collector after downtime. Skipped weeks between recorded runs get a miss.
Repeated runs verify the completed weeks before requesting new data. Each file becomes visible
under its final name only after its contents are synced. An interruption leaves evidence for review.
A failed or interrupted start blocks further attempts for that weekend.

## Inspect and pause

On the Pi, use these commands to check the timer, recent outcomes and receipt locations.

```sh
systemctl list-timers --all quantlab-eodhd.timer
sudo journalctl -u quantlab-eodhd.service -n 20 --no-pager
sudo ls -l /var/lib/quantlab-eodhd/weeks
```

A successful oneshot service returns to inactive between runs. The timer should be active.
Pause with `sudo systemctl disable --now quantlab-eodhd.timer`. Resume with
`sudo systemctl enable --now quantlab-eodhd.timer`. A manual start with
`sudo systemctl start quantlab-eodhd.service` uses the real clock and quota.

## Offline verification

Run the following between collections to check the archive on the Pi. For a restore rehearsal,
substitute the restored state directory. The check reads local files and needs no token.

```sh
sudo /usr/bin/python3 -I -B /opt/quantlab-collector/collect.py --verify /var/lib/quantlab-eodhd
```

The verifier walks from the earliest recorded week to the last. It checks receipt order,
timestamps, the pinned calendar, missing-week markers, all six file hashes and row counts,
then recomputes revision dates and review flags. It fails on gaps, incomplete attempts and
conflicting outcomes. The summary reports the latest completed week. Compare that date with
the expected week and your last independent backup to detect a stale restore. Checksums
alone cannot reveal the disappearance of the entire tail of an archive.

## Review and recovery

Each Saturday directory contains started.json and, after success, six original JSON files and
receipt.json with request bounds, receipt times, code and calendar hashes, file hashes and flags.
Check every file against its recorded SHA-256 before analysis. A review flag indicates a split,
absent dividends, changed daily OHLC or volume, an action revision, or an adjusted return revision
above one basis point. A long outage with fewer than two common sessions yields a review flag
with `revised: null`. Adjusted returns are compared within each vintage. The first collection has
no earlier Pi vintage for comparison. Cross-vendor volume discrepancies still need independent
review. Treat volumes as vendor-reported. A split needs separate share-unit reconciliation.

Inspect failure.json, missed.json and any started.json without a completion receipt. Preserve the
week directory and investigate the service log before the next collection. Automatic retry is
bounded to two additional attempts per transient request. A long Retry-After defers to review.
Archive the private state directory including calls and weeks on independent encrypted storage.
Restore a copy and verify hashes before relying on a backup. The root-owned encrypted
credential is bound to the Pi host key.

## Shared EODHD quota

All cooperating jobs for this account must use the same private Pi state directory and
the collector's file access identity. They serialize on `.lock`, which also coordinates
with the backup exporter. Keep the Mac comparison tool manual. A separate machine, a
copy of the directory or any client that bypasses the lock is invisible to this ledger.

The local budget is **18 calls per UTC day** out of the provider's 20. Unused calls expire
at midnight. The six Mac qualification calls on December 12, 2026 count as `prior_usage`
on that day only. Reservations are at least 6.1 seconds apart across processes, restarts
and UTC midnight, with at most ten in a rolling minute. Every attempt, including retries,
needs a fresh reservation. Timeouts, failed sends and interruptions consume their slots.

The weekly transport records backoff on HTTP 429, HTTP 5xx and transient network failures.
Other jobs using this ledger inherit that delay, even after the final retry, a restart or
a UTC reset. A delay longer than 180 seconds stops the run immediately. A malformed
Retry-After stops the run and retains the normal retry delay. The budget report includes
`next_allowed_at` in UTC. This is the earliest possible time under the current ledger,
subject to the job deadline and any new spending. Checking it reserves nothing.

The weekly collector requires six available calls and enough time for at least five
6.1-second gaps after the first permitted start. When this check fails it stops before
reading the credential or writing a start marker. A manual run after a cooldown or UTC
reset can still collect within the weekend window. Network latency and retries can still
exhaust the remaining time or calls. Leave room for both when planning other jobs.

After installing this version, run the following with the same state access as the
collector. Neither command needs a token or contacts EODHD. The first prints a JSON
snapshot of the budget. **The second spends one slot** for an immediate external attempt.

```sh
python3 -I -B /opt/quantlab-collector/collect.py --quota /var/lib/quantlab-eodhd
python3 -I -B /opt/quantlab-collector/collect.py --reserve /var/lib/quantlab-eodhd
```

Check the exit code before sending. Use the returned `reserved_at` only for that attempt
on the reported `utc_day`. Never stockpile reservations. If the send is delayed, skipped
or uncertain, forfeit that slot. External clients must coordinate actual send times.
For a Python job on the Pi, keep the lock through the request and reserve immediately
before each send, including each retry. Use `quota.defer(seconds)` inside the lock to
share an observed server delay. A client using only the external reservation command
must handle its own response and cannot automatically report provider delays.

```python
from pathlib import Path
import collect

with collect.account(Path("/var/lib/quantlab-eodhd")) as quota:
    if quota.status()["remaining"]:
        quota.reserve()
        send_one_request()  # The job's own single-attempt transport
```

### Recovery and verification

The ledger reuses the existing `calls/YYYY-MM-DD-NN` files and UTC timestamps without
conversion. Before a send, the manager syncs a new reservation, then atomically replaces
`.quota.json` in the Pi state directory. This private checkpoint records the count and
digest of the confirmed reservations and the current cooldown. An interruption between
writes can leave extra reservations. They still count. Missing or changed confirmed
reservations, invalid records, gaps and clock regressions block further spending.

The checkpoint is local to the Pi. The existing encrypted export keeps the immutable
reservations and weekly receipts. Offline verification checks their order, daily limits
and at least six reservations inside every completed batch. It does not create a lock
or checkpoint. If both the ledger and its checkpoint are lost or rolled back together,
a restore alone cannot establish current spending or a pending provider delay. Compare
against the last verified backup, preserve discrepancies and reconcile missing evidence.
When spending is uncertain, wait for a new UTC day and any applicable provider delay
before resuming.

## Deployment

Python 3.13 and systemd are sufficient on the Pi. The active collector and calendar live in
/opt/quantlab-collector. The Pi deployment keeps copies of all collector versions in
the versions subdirectory, named by their SHA-256. Match the code field in each receipt
to the corresponding file. The host credential is loaded by systemd at runtime. Provision it once
on a new Pi with a hidden prompt. Keep it outside Git, synced folders and shell arguments.

```sh
sudo -v
systemd-ask-password 'EODHD token' | sudo -n systemd-creds encrypt --with-key=host --name=eodhd_token - /etc/credstore.encrypted/quantlab-eodhd.cred
sudo chmod 600 /etc/credstore.encrypted/quantlab-eodhd.cred
```

From this directory on the Pi run the following after provisioning.

```sh
python3 -B -m unittest -v test_collect test_quota
sudo install -d -m 755 /opt/quantlab-collector/versions
sudo install -m 644 collect.py "/opt/quantlab-collector/versions/$(sha256sum collect.py | cut -d' ' -f1).py"
sudo install -m 644 collect.py xnys.txt /opt/quantlab-collector/
sudo install -m 644 quantlab-eodhd.service quantlab-eodhd.timer /etc/systemd/system/
sudo systemd-analyze verify /etc/systemd/system/quantlab-eodhd.service /etc/systemd/system/quantlab-eodhd.timer
sudo systemctl daemon-reload
sudo systemctl enable --now quantlab-eodhd.timer
```

The calendar covers collection through December 2028. To regenerate, use the QuantLab locked
Python environment to run generate_calendar.py, review changes and update the date bound and CALENDAR_SHA256 in
collect.py. Preserve the existing calendar and matching collector for old archives.
Rehearse verification on a copy before switching calendar versions, since existing receipts
pin the digest of the entire calendar. Check exceptional exchange closures before evaluating any discrepancy.

The strategy archive, freeze, release and paper commands in the main checkout are independent
of the Pi collector. The Pi has no access to those records. A feed change requires owner review
and a new data contract as described in [the data plan](../DATA.md).

See the [encrypted backup and recovery guide](backup/README.md) for the hourly Mac job,
private Pi export, [Mac failure notifications](backup/README.md#failure-notifications),
key recovery and isolated restore procedures.
