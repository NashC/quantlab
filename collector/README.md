# EODHD archives on the Pi

## Weekly collection

This standalone collector saves private SPY.US and BIL.US observations for secondary feed review.
Each Saturday at 09:00 America/New_York it requests daily bars, dividends and splits for both funds.
Sunday at 18:05 it checks the outcome and records a miss after the 18:00 cutoff. The persistent
timer can also wake the collector after downtime. Skipped weeks between recorded runs get a miss.
Repeated runs verify the completed weeks before requesting new data. Each file becomes visible
under its final name only after its contents are synced. An interruption leaves evidence for review.
A failed or interrupted start blocks further attempts for that weekend.

## Daily ten-ETF archive

The [encrypted backup and monitoring job](backup/README.md) verifies each new daily
snapshot after restoring it on the Mac. The Pi collects independently while the Mac
sleeps. The Mac catches up with the intervening receipts when it reconnects.

| Funds | Endpoints per session | Planned calls |
|---|---|---:|
| SPY, BIL | Daily OHLC, adjusted close and volume, plus dividends and splits | 6 |
| QQQ, IWM, EFA, EEM, TLT, IEF, GLD, VNQ | Daily OHLC, adjusted close and volume only | 8 |

This is a prospective secondary archive. The strategy and weekly qualification pair stay
unchanged. For the other eight funds, see the [separate action rotation](#rotating-action-supplement). Avoid
inferring original share counts or distribution amounts from these bars alone.

From the collector directory, inspect the budget and run the synthetic suite offline.

```sh
python3 -I -B daily.py --plan
python3 -B -m unittest discover
```

The `quantlab-eodhd-daily.timer` wakes the service at 18:15 New York time on
weekdays. The service uses the weekly dynamic user, state directory, credential and lock.
Before any request, the installed service checks for an activation date, the quota
checkpoint, the weekly history and both daily directories. Restore missing state from
verified evidence before resuming. Only a pinned XNYS session can start a batch, from 18:15 local until 23:50 UTC that day.
The UTC cutoff keeps Friday spending separate from Saturday's weekly batch across both
daylight and standard time. A delayed timer outside this window makes no requests.
The [free plan](https://eodhd.com/help/plans) covers one trailing year and the
[provider budget](https://eodhd.com/help/limits) resets at midnight GMT. On an unused
day, 14 requests leave four local slots for retries. The job checks remaining time and
quota before it starts and before each attempt. Retries must leave enough slots and
minimum pacing time for every remaining endpoint. A clock regression before the next
reservation stops the batch.

Each session queries the trailing 365 calendar days through today's close. A missing
session, including a delayed latest bar, fails the batch. Duplicate JSON keys and
identical raw price and volume histories under two different symbols also fail.
This check cannot detect every mislabeled series. Check `days/YYYY-MM-DD/`
for a start marker, the exact validated response bytes and either a final receipt or
evidence of a failed or interrupted attempt. A completed day is immutable. A started
attempt cannot be rerun. The next trading day uses the last complete daily batch, even
after a gap. A subsequent download cannot recreate what was available on a missed day.

Each completed day has a separate `daily-index/YYYY-MM-DD.json` containing SHA-256
checksums of its start marker and receipt. The collector checks every index entry
before spending and replays the latest successful batch. Preserve both directories
together with the quota ledger. If interrupted between the receipt and index writes,
collection stops for investigation. Compare with independent evidence before recovery.
The local index cannot prove integrity if both it and the underlying history are rolled
back together.

### Replay and review

For a stable copy of the shared state directory, run the following offline.

```sh
python3 -I -B daily.py --verify "$RESTORED_STATE"
```

Replay verifies completed batches against the pinned calendar, file checksums, request
bounds, row counts, code fingerprints, reservation timestamps including retries, and
the preceding successful daily batch. Use trusted verifier code. Keep historical Python
sources in `versions/<sha256>.py` in the restored archive or beside the installed
verifier for fingerprint checks. A mismatch exits nonzero. The activation marker
`daily-start.txt` records the first monitored New York calendar date. With this marker
the verifier accepts zero completed days and computes gaps from activation through
elapsed deadlines. Older test archives without a marker require a completed batch
and begin at the earliest surviving folder. Review `failed`, `incomplete`, `missed`
and `review` even after a successful replay.

Inspect `files[filename].revision` in each day's `receipt.json`. The first receipt sets
a baseline. Later reports compare overlapping sessions only, with prior and current
values for raw OHLC or volume changes, dividend and split corrections, additions and
removals. For dividends the report also tracks optional declaration, record and
payment dates from the [corporate actions response](https://eodhd.com/financial-apis/api-splits-dividends).
A null amount denotes an absent event. A null date means the field was unavailable.
A future payment date is allowed for an observed ex-date. Adjusted returns use
consecutive closes within each vintage. Only a difference strictly above one basis point
triggers a return revision. A uniform rescaling alone leaves returns unchanged.
Insufficient overlap, any split or an empty core dividend history also warrants review.

## Inspect and pause weekly collection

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

For manual historical ETF downloads, use the [Mac downloader and Pi request helper](../EODHD_HISTORY.md). They share this ledger, protect scheduled capacity and store the original responses in the Mac research archive.

All cooperating jobs for this account must use the same private Pi state directory and
the collector's file access identity. They serialize on `.lock`, which also coordinates
with the backup exporter. Keep the Mac comparison tool manual. A separate machine, a
copy of the directory or any client that bypasses the lock is invisible to this ledger.

The regular local budget is **18 calls per UTC day**, allowing a return to the free plan. Unused calls expire
at midnight. The six Mac qualification calls on December 12, 2026 count as `prior_usage`
on that day only. Reservations are at least 6.1 seconds apart across processes, restarts
and UTC midnight, with at most ten in a rolling minute. Every attempt, including retries,
needs a fresh reservation. Timeouts, failed sends and interruptions consume their slots.

### Paid subscription

An optional root-owned `/opt/quantlab-collector/subscription.json` activates a shared Historian cap. This example uses the version 2 reservation limit. The dates represent operator limits and do not establish the actual billing or cancellation dates.

```json
{"tier":"historian","starts":"2026-12-13","expires":"2027-01-10","local_limit":500,"max_batch":400,"policy_version":2}
```

Use canonical UTC dates with the start inclusive and expiry exclusive. The cap is 19–500 reservations with `policy_version: 2`. Existing policies without a version support 19–200. Paid policies also have a separate 80,000-unit ceiling for reserved EODHD calls per UTC day across the shared ledger. Changing policies carries forward the same day's reservations and units. An absent, future or expired policy uses the free budget. Invalid, linked or group/world-writable configuration blocks new reservations. Keep credentials out of this file. Remove the active configuration on an early downgrade. A job already holding the lock uses the policy loaded at its start and enforces its expiry at reservation time.

Before activating, upgrade the Mac collector verifier used by backup, market and worldwide maintenance, and use a historical acquisition checkout that supports the policy version. Preserve the installed layout. Update the Pi collector, history helper and worldwide request helper between jobs while holding the shared state lock. Keep every prior version. From the trusted repository root on the Pi, with the validated policy saved outside Git at `$HOME/subscription.json`, run the following.

```sh
sudo /bin/sh -s -- "$PWD" "$HOME/subscription.json" <<'SH'
set -eu
cd "$1"
dest=/opt/quantlab-collector
(
    flock -n 9
    /usr/bin/python3 -I -B collector/collect.py --verify /var/lib/quantlab-eodhd
    for module in collect.py history_request.py historian_request.py; do
        hash=$(sha256sum "collector/$module" | cut -d' ' -f1)
        install -o root -g root -m 644 "collector/$module" "$dest/versions/$hash.py"
        install -o root -g root -m 644 "$dest/versions/$hash.py" "$dest/.$module.new"
        mv "$dest/.$module.new" "$dest/$module"
    done
    install -o root -g root -m 644 "$2" "$dest/.subscription.new"
    mv "$dest/.subscription.new" "$dest/subscription.json"
) 9</var/lib/quantlab-eodhd/.lock
SH
echo budget | sudo /opt/quantlab-collector/run-history-request.sh
```

Each paid reservation records its policy. Offline replay validates that term even after expiry or removal. Slot names keep their original minimum two digits and sort numerically. The [historical queue](../EODHD_HISTORY.md#sector-and-industry-queue) requires an active term for fresh sector and industry requests. Recovering a cached response remains possible after expiry. The shared budget protects scheduled slots and call units even during a paid term.

For the [worldwide archive](../HISTORIAN.md), the optional integer `max_batch` allows 1 through 400 single-unit history endpoints per reservation. Omitting it keeps one request per slot. Only the worldwide helper can group jobs. Each grouped reservation records its unit cost and a SHA-256 digest of the ordered request list before the first request. The history budget reports how many single-call slots are usable under both limits. The worldwide recurring job uses its own 54,000-unit and 300-endpoint group limits. The full cost of an interrupted group stays reserved. Preserve compatible verifiers after the term ends.

### Earlier one-time allowances

On **December 13, 2026 UTC only**, the owner approved 15 additional Historian attempts
after the 18 regular slots were used. Only the history helper exposes those slots,
for EEM, EFA, GLD, TLT and VNQ from May 30, 2007 through December 11, 2026.
Indices 18 through 32 in the same ledger require the `historian_backfill` purpose.
Pacing, retries and the scheduled jobs' limits are unchanged. The allowance expires
automatically at midnight UTC. Keep the dated validation rule in the collector,
Mac backup and market verifiers for future restores, including after downgrade.
Older verifiers reject the extra reservations.

A separate approval on that same UTC day covers up to 27 additional attempts
at indices 33 through 59 with purpose `historian_inception`. Only the nine
[first-close windows](../HISTORY_COVERAGE.md#first-close-targets) before BIL's
first close qualify, each ending December 11, 2026. The common end date lets us
compare the original observations for revisions. The earlier five-fund request
windows cannot spend these slots. Both allowances expire at the same UTC reset.

### Pacing and reservations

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

The daily-enabled encrypted export includes the checkpoint, immutable reservations,
daily index, activation dates, weekly and daily receipts and rotating supplements.
Offline verification checks their order, daily limits and the reservations for each
batch. Expect six weekly, fourteen daily and two supplemental calls before retries. It does not create a lock
or checkpoint. If both the ledger and its checkpoint are lost or rolled back together,
a restore alone cannot establish current spending or a pending provider delay. Compare
against the last verified backup, preserve discrepancies and reconcile missing evidence.
When spending is uncertain, wait for a new UTC day and any applicable provider delay
before resuming.

## Upgrade an existing weekly installation

Use a trusted release of this directory on each host. Upgrade between runs, after
a successful weekly collection. Keep the existing credential and both vaults.
Between collections, stop the daily timer and any installed action timer with
`sudo systemctl stop quantlab-eodhd-daily.timer quantlab-eodhd-actions.timer`.
Omit timers that have never been installed. Leave existing timers enabled.
The installer replays existing daily history with the candidate verifier before
replacing the active modules. Restart the timers after verifying the upgraded backup.

1. On the Mac run `sh backup/install-mac.sh --stage` with both LaunchAgents already
   loaded. Update the [market tools](../market/README.md) if installed. Check a forced restore of the weekly archive using the new verifier.
2. On the Pi run the offline checks below. The installer verifies the existing
   units and calendar, preserves historical code, seals the existing call ledger
   under the collector identity and loads the expanded exporter. It leaves the
   new timers off. Repeating preparation preserves the original activation date.

```sh
python3 -B -m unittest discover
(cd backup && python3 -B -m unittest discover)
sudo sh install-pi.sh
```

3. On the Mac [force a verified restore](backup/README.md#operation). Require both
   vaults to succeed, the expected weekly date and a healthy daily check. Before
   the first session the daily status should be `WAITING`. A temporary disabled
   timer notice is possible during preparation.
4. On the Pi enable both timers and inspect the next runs. On the Mac run
   `alerts.py` from the installed directory followed by `alerts.py --report`.

```sh
sudo systemctl enable --now quantlab-eodhd-daily.timer quantlab-eodhd-actions.timer
systemctl list-timers --all 'quantlab-*'
sudo journalctl -u quantlab-eodhd-daily.service -n 20 --no-pager
```

After the first eligible collection confirm ten ETFs, fourteen response files,
the day's index and restored receipt, and the expected ledger charge including
any retries. Check the separate action pair and the remaining budget. Pause both
with `sudo systemctl disable --now quantlab-eodhd-daily.timer quantlab-eodhd-actions.timer`.
Leave the expanded exporter and existing state intact for recovery. A paused timer
and missing sessions remain visible in alerts. Never rewrite the start marker to
hide a missed session.

## Weekly deployment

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

## Rotating action supplement

P4.16b adds a separate weekday timer at 18:20 New York time. The original 14-request daily receipt remains independently replayable. After verifying that receipt and the quota ledger, the supplement requests dividends and splits for one more ETF over the same trailing window. It reuses the price response with its original receipt time. The normal budget is 16 of 18 local slots. The weekly pair keeps its existing schedule.

```sh
python3 -I -B collector/actions.py --plan
python3 -I -B collector/actions.py --verify "$RESTORED_STATE"
```

IEF comes first, followed by QQQ, IWM, EFA, EEM, TLT, GLD and VNQ. The rotation advances only on publication. Insufficient quota, a holiday or a missing primary batch spends no supplemental calls. A started attempt cannot be repeated that day. Compare overlapping sessions against the previous completed **same-fund** receipt. Empty dividends and observed splits warrant review. Empty split lists only speak to the verified price window. Use each restored `actions/YYYY-MM-DD` folder as a distinct [evidence input](../EVIDENCE_BATCH.md). These supplemental observations remain outside the daily warehouse partitions.

For an existing deployment, stage the updated Mac backup and market verifiers before accepting the expanded Pi export. Preserve the previous installation files. Between sessions, pause both daily timers if installed and wait for all collectors to finish. Run `sudo sh collector/install-pi.sh` from the reviewed release. The installer preserves source versions and prepares the private start marker. Verify a fresh encrypted Mac restore including the action deployment files, then enable the daily and action timers with `sudo systemctl enable --now quantlab-eodhd-daily.timer quantlab-eodhd-actions.timer`. Check both next triggers and monitor status. If action checks fail, pause the supplemental timer and retain the extended exporter and verifier for existing records. Never delete the activation marker to clear a gap.

The Mac reports missing supplemental receipts for completed primary days from 18:50 local, plus incomplete attempts and changed action reports. A sleeping Mac checks on wake. Failed or missing primary days remain on the separate daily monitor.
