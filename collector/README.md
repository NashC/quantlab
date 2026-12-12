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
The local limit is 18 reservations per UTC day, including six reserved for the Mac check on
December 12, 2026, with at least 6.1 seconds between reservations. Other clients share the EODHD
account allowance. Keep the Mac comparison tool manual. Archive the private state directory
including calls and weeks on independent encrypted storage. Restore a copy and verify hashes
before relying on a backup. The root-owned encrypted credential is bound to the Pi host key.

## Deployment

Python 3.13 and systemd are sufficient on the Pi. The active collector and calendar live in
/opt/quantlab-collector. The Pi deployment keeps copies of both collector versions in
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
python3 -B -m unittest -v test_collect
sudo install -d -m 755 /opt/quantlab-collector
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
