"""Offline Mac maintenance for the worldwide Historian. Never starts the downloader."""

import argparse
import fcntl
import json
import os
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

import duckdb

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from quantlab import historian as h, historian_daily as daily, historian_resume as resume
from quantlab import world_database as world, world_quality, world_trade_dates
from quantlab.codec import digest, json_bytes
from quantlab.records import _sync

BASE = world.DEFAULT / "maintenance"
VINTAGE = str(daily.VINTAGE)
SOURCE = h.ROOT / f"{VINTAGE}.sqlite"
OUTPUT = world.DEFAULT / f"world-{VINTAGE}-v{world.SCHEMA}.duckdb"
FIRST_RUN = daily.FIRST - timedelta(days=1)
BATCH = 9000


def acquisition(clock):
    """Report local request bounds only. The Pi owns the shared provider allowance."""
    day = clock.date()
    if (resume.BASE / "daily.finished").is_file():
        return dict(state="eligible_queue_finished", quiet=True), []
    if not FIRST_RUN <= day < daily.EXPIRES:
        return dict(state="outside_term", quiet=True), []
    checkpoint = resume.BASE / f"{day}.json"
    daily_run = day >= daily.FIRST
    limit = daily.LIMIT if daily_run else resume.MAX_REQUESTS
    cutoff = clock.replace(hour=20 if daily_run else 3, minute=0 if daily_run else 28,
                           second=0, microsecond=0)
    if not checkpoint.exists():
        missed = (clock.hour, clock.minute) >= (1, 0)
        return dict(state="missing", quiet=clock >= cutoff), ["missing_run"] if missed else []
    data = h._json(checkpoint.read_bytes())
    updated = datetime.fromisoformat(data["updated"])
    state, count = data["state"], data["requested"]
    h.require(data["vintage"] == VINTAGE and updated.utcoffset() == timedelta(0)
              and updated <= clock + timedelta(minutes=1) and type(count) is int and 0 <= count <= limit
              and data["starts"][:10] == str(day), "Invalid acquisition checkpoint")
    h.require(state in daily.DONE | {"armed", "checking", "paused", "saved", "backup_break", "verifying",
                                     "window_closed", "auditing", "audited", "downloading", "awaiting_restore",
                                     "unavailable", "waiting", "failed"}, "Unknown acquisition state")
    done = state in daily.DONE or state == "window_closed"
    problems = []
    if state in {"stopped", "provider_stop", "failed"}:
        problems.append("collection_stopped")
    if not done and (min(clock, cutoff) - updated > timedelta(minutes=100)
                     or clock >= cutoff and data.get("in_flight") and clock-updated > timedelta(minutes=15)):
        problems.append("collection_stale")
    return dict(state=state, updated=data["updated"], requested=count, local_limit=limit,
                local_headroom=limit-count, deferred=len(data["deferred"]),
                in_flight=len(data.get("in_flight", [])), quiet=done or clock >= cutoff), problems


def audit_module():
    root = Path(__file__).resolve().parents[1]
    collector = (root.parent if root.name == "src" else root) / "collector"
    sys.path[:0] = [str(collector / "backup"), str(collector)]
    import audit_world
    return audit_world


def reconcile(prior=None):
    return audit_module().reconcile(prior={VINTAGE: prior} if prior else None)


def _seal(report):
    # Detect torn or accidentally edited verification records. This is local
    # consistency checking only. Standalone full replay remains available.
    return digest(json_bytes({k: v for k, v in report.items() if k != "verification_digest"}))


def prefix(result):
    return dict(responses=result["responses"], sha256=result["prefix_sha256"])


def certify(report, previous):
    """Match the replayed database to the exact restored archive and reservation ledger."""
    db = report["database"]
    target = prefix(db)
    if previous:
        old = previous["prefix"]
        h.require(target["responses"] > old["responses"] or target == old,
                  "Previously audited archive truncated or changed")
    if not db["caught_up"] or not report["acquisition"]["quiet"]:
        return "acquiring"
    h.require(db["verified"] is True, "Database replay required")
    snapshots = {k: v["snapshot"] for k, v in report["backups"].items()}
    if (previous and previous["prefix"] == target and previous["snapshots"] == snapshots
            and previous["projection_key"] == db["projection_key"]):
        return "previously_verified"
    received = datetime.fromisoformat(report["last_received"])
    if any(datetime.fromisoformat(job["checked"]) < received for job in report["backups"].values()):
        return "awaiting_backup"
    # Avoid starting a shared-lock reconciliation close to the next UTC run.
    clock = h.now()
    if clock.hour >= 23 and daily.FIRST <= clock.date()+timedelta(days=1) < daily.EXPIRES:
        return "deferred"
    report["stage"] = "restore_and_quota"
    audit = reconcile(previous["prefix"] if previous else None)
    h.require(report["backups"] == h._backup_status(h.HOME, h.now()), "Backup changed before audit")
    h.require(audit["backup_integrity"] == "PASS"
              and audit["archives"][VINTAGE]["verified_prefix"] == target, "Restore prefix mismatch")
    report["last_verified"] = dict(prefix=target, checked=h.now().isoformat(),
                                   reserved_units_all_archives=audit["reserved_units_matched"],
                                   snapshots=snapshots, projection_key=db["projection_key"])
    return "verified"


def maintain(report):
    report["stage"] = "acquisition"
    report["acquisition"], problems = acquisition(h.now())
    report["issues"].extend(problems)
    report["stage"] = "storage"
    report["capacity"] = h.capacity(h.HOME)
    world.room(OUTPUT.parent, report["capacity"]["restore_bytes"])
    report["stage"] = "refresh"
    db = report["database"] = world.refresh(SOURCE, OUTPUT, limit=BATCH, replay_base=report.get("projection_key"))
    if not db["verified"]:
        report["stage"] = "replay"
        checked = world.refresh(SOURCE, OUTPUT, verify=True)
        h.require(checked["verified"] and prefix(checked) == prefix(db), "Projection changed during replay")
        db.update(checked, added=db["added"])
        report["replay"] = "full"
    else:
        report["replay"] = "incremental" if db["added"] else "unchanged"
    report["projection_key"] = db["projection_key"]
    report["stage"] = "inventory"
    with closing(h.connection(SOURCE)) as source:
        stamp, = source.execute("SELECT received FROM responses WHERE rowid=?", (db["responses"],)).fetchone()
        report["last_received"] = stamp
        directories = len(h.catalog(source))
    with duckdb.connect(str(OUTPUT), read_only=True) as conn:
        rows = conn.execute("""SELECT count(*) FROM (
            SELECT DISTINCT market,code FROM listings WHERE addressable)""").fetchone()[0]
        total, histories = conn.execute("SELECT count(*),count(code) FROM receipts").fetchone()
        (checkpoint,) = conn.execute("SELECT * FROM checkpoint").fetchall()
        h.require(world._projection_key(checkpoint) == db["projection_key"],
                  "Concurrent database change")
    report["queue"] = dict(known_addresses=rows, history_endpoints_remaining=3*rows-histories,
                           pending_directories=directories-(total-histories-1))
    if db["pending_at_finish"] > BATCH:
        report["issues"].append("refresh_backlog")
    report["stage"] = "backups"
    report["backups"] = h._backup_status(h.HOME, h.now())
    if any(h.now()-datetime.fromisoformat(job["checked"]) > timedelta(minutes=100)
           for job in report["backups"].values()):
        report["issues"].append("backup_lag")
    # A long import can span a UTC window change. Never use yesterday's
    # quiet state to take the shared audit lock during today's collection.
    report["acquisition"], problems = acquisition(h.now())
    report["issues"].extend(problems)
    report["verification"] = certify(report, report.get("last_verified"))
    if report["verification"] == "awaiting_backup" and h.now()-datetime.fromisoformat(stamp) > timedelta(minutes=100):
        report["issues"].append("backup_lag")
    report["stage"] = "complete"


def notify():
    subprocess.run(["/usr/bin/osascript", "-e",
                    'display notification "Check the local Historian maintenance status." with title "QuantLab"'],
                   check=True, capture_output=True, timeout=15)


def publish_quality(proof):
    path = BASE / "batch-quality.json.gz"
    reset = None
    try:
        previous = world_quality.read_snapshot(path) if path.exists() else None
    except world_quality.InvalidSnapshot:
        previous = None
        reset = "invalid_snapshot"
    if previous and previous["report"]["report_version"] != world_quality.VERSION:
        previous = None
        reset = "report_version_changed"
    report, index = world_quality.build(OUTPUT, SOURCE, proof=proof, previous=previous, reuse=True)
    h.require(report["projection_verified"], "Projection changed before quality reporting")
    if previous is None or json_bytes(report) != json_bytes(previous["report"]):
        world_quality.write_snapshot(path, report, index, replace=True)
    status = dict(file=path.name, checkpoint=report["checkpoint"], state=report["database_state"],
                  projection_lag_receipts=report["projection_lag_receipts"])
    if reset:
        status["comparison_reset"] = reset
    return status, report


def publish_venue_coverage(quality):
    from quantlab import world_venue_coverage

    baseline_path = BASE / "venue-coverage-baseline.json.gz"
    path = BASE / "venue-coverage.json.gz"
    first_path = BASE / "venue-coverage-first.json.gz"
    if baseline_path.exists() or baseline_path.is_symlink():
        baseline = world_quality.read_snapshot(baseline_path)["report"]
    else:
        world_quality.write_snapshot(baseline_path, quality, [])
        baseline = quality
    try:
        saved = world_quality.read_snapshot(path)["report"] if path.exists() else {}
    except world_quality.InvalidSnapshot:
        saved = {}
    current = quality["checkpoint"]
    previous = baseline["checkpoint"]
    if saved.get("checkpoint") != current or saved.get("baseline_checkpoint") != previous:
        coverage = world_venue_coverage.build(OUTPUT, previous=baseline, current=quality)
        saved = dict(report_version=1, checkpoint=current, baseline_checkpoint=previous, coverage=coverage)
        world_quality.write_snapshot(path, saved, [], replace=True)
    if saved["coverage"]["state"] == "reported" and not first_path.exists():
        world_quality.write_snapshot(first_path, saved, [])
    status = dict(file=path.name, state=saved["coverage"]["state"], checkpoint=current,
                  baseline_checkpoint=previous, projection_lag_receipts=quality["projection_lag_receipts"])
    if first_path.exists():
        first = world_quality.read_snapshot(first_path)["report"]
        h.require(first["baseline_checkpoint"] == previous and first["checkpoint"]["responses"] <= current["responses"]
                  and first["coverage"]["state"] == "reported", "First venue coverage does not match this baseline")
        status.update(first_file=first_path.name, first_checkpoint=first["checkpoint"])
    return status


def replace_json(path, value):
    h.require(not path.is_symlink(), "Unexpected maintenance report link")
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temporary = Path(tmp.name)
        try:
            tmp.write(json.dumps(value, indent=2, sort_keys=True).encode())
            tmp.flush()
            os.fsync(tmp.fileno())
            os.replace(temporary, path)
            _sync(path.parent)
        finally:
            temporary.unlink(missing_ok=True)


def publish_window(report):
    from quantlab import historian_window

    day = h.now().date()
    if not historian_window.FIRST_WINDOW <= day < daily.EXPIRES:
        return dict(state="outside_term")
    path = BASE / f"acquisition-window-{day}.json"
    previous = BASE / f"acquisition-window-{day-timedelta(days=1)}.json"
    window = historian_window.report(day, maintenance=report, source=SOURCE, database=OUTPUT)
    try:
        baseline = historian_window.read_json(previous, optional=True)
        window["storage"]["change"] = historian_window.storage_delta(baseline, window)
    except (OSError, ValueError, KeyError, TypeError):
        # Bad storage history must not suppress current receipt or recovery counts.
        window["storage"]["change"] = dict(state="baseline_invalid")
    replace_json(path, window)
    return dict(file=path.name, utc_day=str(day), state=window["window"]["phase"],
                saved=window["saved"]["receipts"], complete_histories=window["saved"]["complete_histories"],
                pending_import=window["recovery"]["pending_import"], pending_restore=window["recovery"]["pending_restore"],
                required_per_day=window["queue"]["required_per_day"])


def run_diagnostic(report, name, publish):
    try:
        report[name] = publish()
    except Exception as exc:
        report[name] = dict(state="unavailable", error=type(exc).__name__)
        report["issues"].append(name)


def publish_diagnostics(report):
    run_diagnostic(report, "acquisition_window", lambda: publish_window(report))
    try:
        report["batch_quality"], quality = publish_quality(report["database"])
    except Exception as exc:
        # Replay and restore results remain valid for their own checkpoint.
        report["batch_quality"] = dict(state="unavailable", error=type(exc).__name__)
        report["issues"].append("batch_quality")
        return
    run_diagnostic(report, "cleaning_preview",
                   lambda: world_trade_dates.publish_preview(OUTPUT, quality, BASE / "trading-date-preview.json.gz"))
    run_diagnostic(report, "venue_coverage", lambda: publish_venue_coverage(quality))


def run(*, alerts=False):
    BASE.mkdir(mode=0o700, exist_ok=True)
    h.require(BASE.resolve() == BASE and not BASE.stat().st_mode & 0o077, "Private folder required")
    path = BASE / "status.json"
    with (BASE / "maintenance.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        previous = {}
        report = dict(vintage=VINTAGE, started=h.now().isoformat(), stage="checkpoint",
                      issues=[], research_authorized=False, verification="unverified")
        try:
            if path.exists():
                previous = h._json(path.read_bytes())
                h.require(isinstance(previous, dict) and previous["vintage"] == VINTAGE, "Wrong checkpoint")
                if previous.get("verification_digest") != _seal(previous):
                    previous = {}
                else:
                    report["last_verified"] = previous.get("last_verified")
                    report["projection_key"] = previous.get("projection_key")
            maintain(report)
        except Exception as exc:
            report["issues"].append(report["stage"])
            report["error"] = type(exc).__name__
        if report["stage"] == "complete" and "error" not in report:
            publish_diagnostics(report)
        issues = sorted(set(report["issues"]))
        report["issues"] = issues
        prior_sent = previous.get("sent", []) if isinstance(previous, dict) else []
        if not isinstance(prior_sent, list) or not all(isinstance(v, str) for v in prior_sent):
            prior_sent = []
        report["sent"] = sorted(set(issues).intersection(prior_sent))
        if alerts and report["sent"] != issues:
            try:
                notify()
                report["sent"] = issues
            except (OSError, subprocess.SubprocessError):
                report["notification_failed"] = True
        report["finished"] = h.now().isoformat()
        report["verification_digest"] = _seal(report)
        replace_json(path, report)
        return report


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--scheduled", action="store_true", help="Send a local notification on new failures")
    mode.add_argument("--status", action="store_true", help="Inspect the last run without refreshing")
    args = parser.parse_args()
    if args.status:
        report = h._json((BASE / "status.json").read_bytes())
        h.require(report["vintage"] == VINTAGE and report.get("verification_digest") == _seal(report),
                  "Verification record changed. Run maintenance again")
        age = h.now() - datetime.fromisoformat(report["finished"])
        report["stale"] = not timedelta(0) <= age < timedelta(minutes=100)
    else:
        report = run(alerts=args.scheduled)
    print(json.dumps(report, indent=2))
    return 2 if report["issues"] or report.get("stale") else 0


if __name__ == "__main__":
    sys.exit(main())
