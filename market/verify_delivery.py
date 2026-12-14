"""Read-only commissioning check from a fresh collector restore to the published warehouse."""
import argparse
import json
import os
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import warehouse as w
import health

b, c = w.b, w.c
# Keep the publication order, even after the CLI sorts JSON object keys.
PAGES = ("health.html", "dashboard.html")


def compare_pi(expected):
    # Use the same bounded, read-only export as the backup. No provider requests.
    command = ("/usr/bin/nc -d -U -w 120 /run/quantlab-export.sock"
               f" | /usr/bin/head -c {b.MAX_EXPORT + 1}")
    payload = b.run([*b.SSH, b.HOST, command], timeout=155, label="Pi export")
    b.require(payload, "Pi export empty. Check for a busy collector lock or failed export service and retry")
    b.require(len(payload) <= b.MAX_EXPORT, "Pi export exceeds the backup limit")
    b.require(c.sha(payload) == expected, "Pi export differs from the checkpoint, check the next backup")


def compare_rows(db, cadence, stamp, rows, *, partitions=None):
    """Check full rows in both directions, including empty and withdrawn payments."""
    for table, schema in w.SCHEMA.items():
        db.execute(f"CREATE OR REPLACE TEMP TABLE expected AS SELECT unnest(?::STRUCT({schema})[], "
                   "recursive := true)", [rows[table]])
        delta = db.execute(f"""WITH actual AS (FROM {table}_at(?, ?))
            SELECT count(*) FROM (
                (FROM actual EXCEPT ALL FROM expected) UNION ALL
                (FROM expected EXCEPT ALL FROM actual))""", [cadence, stamp]).fetchone()[0]
        b.require(not delta, f"{cadence} {table} cutoff replay mismatch")
        if partitions is not None:
            # An extra row bearing an unknown receipt never appears in *_at.
            # Check the exact partition too, including its receipt association.
            delta = db.execute("""WITH actual AS (FROM read_parquet(?))
                SELECT count(*) FROM (
                    (FROM actual EXCEPT ALL FROM expected) UNION ALL
                    (FROM expected EXCEPT ALL FROM actual))""", [str(partitions[table])]).fetchone()[0]
            b.require(not delta, f"{cadence} {table} partition mismatch")


def replay(db, root, folder, batches, cadence, now, observations):
    prefix = "days/" if cadence == "daily" else "weeks/"
    # Validates each charge against its original policy, including days shared
    # with historical acquisitions. Today's live limit may differ.
    ledger = c.Quota(folder, None) if cadence == "daily" else None
    previous = {table: [] for table in w.SCHEMA}
    last = None
    captures = []
    for key, batch in sorted(batches.items()):
        if not key.startswith(prefix):
            continue
        path = folder / key
        meta = c.read(path)
        stamp = datetime.fromisoformat(meta["completed"])
        b.require(batch["completed"] == meta["completed"] and stamp <= now
                  and (last is None or last < stamp), "inconsistent completion time")
        rows, pairs, coverage = w.extract(path.parent, cadence)
        observations.append((stamp, key, pairs))
        b.require(batch.get("coverage", {}) == coverage, "revision summary differs from receipt")
        b.require(all(batch["tables"][k]["rows"] == len(v) for k, v in rows.items()),
                  "manifest row count differs from receipt")
        compare_rows(db, cadence, stamp - timedelta(microseconds=1), previous)
        paths = {name: root / (part["sha256"] + ".parquet") for name, part in batch["tables"].items()}
        compare_rows(db, cadence, stamp, rows, partitions=paths)
        previous, last = rows, stamp
        item = dict(vintage=path.parent.name, receipt=batch["receipt"], completed=meta["completed"],
                    rows={name: len(values) for name, values in rows.items()})
        if cadence == "daily":
            files = meta["files"]
            used = sum(len(f["attempts"]) for f in files.values())
            day = stamp.astimezone(UTC).date()
            charged = ledger.counts.get(day, 0) + c.PRIOR_USAGE.get(day, 0)
            b.require(len(w.universe.PLAN) <= used <= charged, "daily ledger mismatch")
            symbols = {r["symbol"] for r in rows["bars"] if r["session"] == item["vintage"]}
            b.require(symbols == set(w.universe.SYMBOLS), "incomplete closing session")
            revisions = [f["revision"] for f in files.values()]
            item.update(symbols=len(symbols), attempts=used, retries=used - len(w.universe.PLAN),
                        utc_day_charged=charged, previous=meta["previous"], flags=meta["flags"],
                        compared=sum(r["status"] == "compared" for r in revisions),
                        changed_fields=sum(len(r["changes"]) for r in revisions))
        captures.append(item)
    compare_rows(db, cadence, now, previous)
    return captures


def _supplements(folder, daily, actions, now):
    """Account for new action calls once. The copied price uses the primary reservation."""
    if actions is None:
        return []
    results = []
    for batch in daily:
        stamp = batch["vintage"]
        symbol = actions["completed"].get(stamp)
        if symbol is None:
            continue
        path = folder / "actions" / stamp / "receipt.json"
        meta = c.read(path)
        b.require(datetime.fromisoformat(batch["completed"]) <= datetime.fromisoformat(meta["completed"]) <= now,
                  "inconsistent supplemental completion time")
        b.require(meta["daily_receipt_sha256"] == batch["receipt"], "supplemental primary receipt mismatch")
        files = [meta["files"][f"{symbol}-{k}.json"] for k in ("div", "splits")]
        attempts = sum(len(row["attempts"]) for row in files)
        total = batch["attempts"] + attempts
        charged = batch["utc_day_charged"]
        b.require(2 <= attempts and total <= charged, "supplemental ledger mismatch")
        results.append(dict(vintage=stamp, symbol=symbol, receipt=c.sha(path.read_bytes()),
                            daily_receipt_sha256=meta["daily_receipt_sha256"],
                            completed=meta["completed"], attempts=attempts, retries=attempts - 2,
                            primary_and_supplement_attempts=total, other_utc_day_charges=charged - total,
                            previous=meta["previous"], flags=meta["flags"],
                            compared=sum(row["revision"]["status"] == "compared" for row in files),
                            changed_fields=sum(len(row["revision"]["changes"]) for row in files)))
    b.require(len(results) == len(actions["completed"]), "missing supplemental batch")
    return results


def launch_sessions(status, daily, supplements):
    """Keep scheduled opportunities fixed even if later successful captures compare cleanly."""
    dates = w.hashed(c.CALENDAR, c.CALENDAR_SHA256).decode("ascii").splitlines()
    sessions = [day for day in dates if day >= status["start"]][:2]
    b.require(len(sessions) == 2, "calendar lacks two launch sessions")
    primary = {row["vintage"]: row for row in daily}
    rotating = {row["vintage"]: row for row in supplements}
    actions = status.get("actions")
    result = []
    for day in sessions:
        batch, extra = primary.get(day), rotating.get(day)
        capture = next((key for key in ("missed", "failed", "incomplete") if day in status[key]),
                       "verified" if batch else "waiting")
        if actions is None or day < actions["start"]:
            supplement = "inactive"
        elif not batch:
            supplement = "no_primary"
        else:
            supplement = next((key for key in ("missed", "failed") if day in actions[key]),
                              "verified" if extra else "pending")
        # Distinguish zero changes after comparison from a baseline or missing receipt.
        changes = None
        if batch and batch["previous"] is not None and batch["compared"] == len(w.universe.PLAN):
            changes = batch["changed_fields"]
        result.append(dict(session=day, primary=capture, receipt=batch["receipt"] if batch else None,
                           previous=batch["previous"] if batch else None, compared_changes=changes,
                           supplement=supplement, symbol=extra["symbol"] if extra else None,
                           supplement_receipt=extra["receipt"] if extra else None))
    return result


def verify(root=w.ROOT, *, live=False, now=None):
    now = now or datetime.now(UTC)
    point = w.checkpoint()
    version = (root / "CURRENT").read_text().strip()
    manifest = w.load(root, version)
    b.require(all(manifest[k] == point[k] for k in ("digest", "snapshot", "through"))
              and manifest["calendar"] == c.CALENDAR_SHA256, "warehouse behind or inconsistent")
    if live:
        compare_pi(point["digest"])
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "verified"
        restored = b.restored_evidence(point["snapshot"], point["digest"], folder)
        b.require(all(restored[k] == point[k] for k in ("history", "through", "quota"))
                  and restored.get("subscriptions") == point.get("subscriptions"),
                  "restore differs from checkpoint")
        # The missing-session list can advance with the clock between backup and replay.
        b.require(all(restored["daily"][k] == point["daily"][k] for k in
                      ("verified", "latest", "failed", "incomplete", "review", "start")),
                  "daily summary differs from restore")
        actions = restored["daily"].get("actions")
        b.require(actions == point["daily"].get("actions"), "supplemental summary differs from restore")
        receipts = {key: value for key, value in restored["history"].items()
                    if key.startswith(("days/", "weeks/")) and key.endswith("/receipt.json")}
        batches = manifest["batches"]
        b.require(receipts == {k: v["receipt"] for k, v in batches.items()}, "receipt inventory mismatch")
        observations = []
        with w.connect(root, version) as db:
            weekly = replay(db, root, folder, batches, "weekly", now, observations)
            daily = replay(db, root, folder, batches, "daily", now, observations)
        supplements = _supplements(folder, daily, actions, now)
        # Intact Parquet rows alone cannot establish that the published discrepancy
        # history preserved every withdrawal, review and intervening revision.
        calendar = w.hashed(c.CALENDAR, manifest["calendar"]).decode("ascii").splitlines()
        ref, digest = w.comparison_reference(Path(tmp), calendar)
        b.require(digest == manifest["reference"], "comparison pin changed")
        captures = [(key, pairs) for _, key, pairs in sorted(observations)]
        investigation = w.investigate.follow(captures, ref, w.q.weekly_ends(calendar))
        b.require(json.dumps(investigation, sort_keys=True, default=str)
                  == json.dumps(manifest["investigation"], sort_keys=True), "investigation replay mismatch")
    status = health.daily_quality.status(restored, now)
    b.require(status.get("ok") is True, "invalid daily status")
    b.require((root / "CURRENT").read_text().strip() == version and w.checkpoint() == point,
              "checkpoint changed during replay")
    launch = launch_sessions(status, daily, supplements)
    first, second = launch
    return dict(as_of=now.isoformat(), snapshot=point["snapshot"], manifest=version,
                export_sha256=point["digest"], launch_sessions=launch, comparison_sha256=digest,
                investigation_events=len(investigation["events"]),
                pi_export_matched=True if live else None, weekly=weekly, daily=daily, supplements=supplements,
                status=status, first_scheduled_session=first["session"],
                first_delivery_verified=first["primary"] == "verified",
                launch_comparison_verified=(first["primary"] == second["primary"] == "verified"
                                            and second["previous"] == first["session"]
                                            and second["compared_changes"] is not None),
                revisions_verified=len(daily) >= 2 and all(
                    item["compared"] == len(w.universe.PLAN) for item in daily[1:]))


def published(report, root=w.ROOT):
    job = c.read(b.BASE / "status.json")["collector"]
    now = datetime.fromisoformat(report["as_of"])
    b.require(job.get("ok") is True and not job.get("pending")
              and job["snapshot"] == report["snapshot"] and job["daily"] == report["status"]
              and health.fresh(job, now, 100), "backup status stale or inconsistent")
    state, block = health.daily_coverage(w.load(root, report["manifest"]), job, job["daily"]["status"],
                                        "Verified", now)
    def matches(path):
        page = path.read_text()
        return (page.count('id="mh-daily"') == 1 and block in page
                and page.count("Collector snapshot <code>") == 1
                and f'Collector snapshot <code>{report["snapshot"][:12]}</code>' in page)

    report["pages"] = {name: matches(root / name) for name in PAGES}
    report["pages_match"] = all(report["pages"].values())
    report["coverage"] = state
    monitor = c.read(b.BASE / "alerts.json")
    report["monitor_ok"] = (health.alerts.report(now) == "OK" and monitor.get("daily_active") is True
                            and ("actions" not in report["status"] or monitor.get("actions_active") is True)
                            and (not report["daily"] or datetime.fromisoformat(monitor["checked"]) >=
                                 datetime.fromisoformat(job["checked"])))
    b.require((root / "CURRENT").read_text().strip() == report["manifest"]
              and c.read(b.BASE / "status.json")["collector"] == job
              and c.read(b.BASE / "alerts.json") == monitor, "publication changed during replay")


def commissioning(report):
    """Separate a successful recovery rehearsal from evidence of scheduled daily operations."""
    status = report["status"]
    actions = status.get("actions")
    pages = report["pages"]
    b.require(isinstance(pages, dict) and set(pages) == set(PAGES)
              and all(type(ok) is bool for ok in pages.values()), "Expected two page verdicts")
    problems = [name for name in PAGES if not pages[name]]
    if not report["monitor_ok"]:
        problems.append("monitor")
    if report["coverage"] == "Attention":
        problems.append("coverage")
    problems.extend(k for k in ("failed", "missed", "incomplete") if status[k])
    pending = []
    if actions is not None:
        problems.extend("actions_" + k for k in ("failed", "missed") if actions[k])
        # A fresh primary receipt can reach the Mac before its rotating supplement is due.
        pending = [row["vintage"] for row in report["daily"] if row["vintage"] >= actions["start"]
                   and row["vintage"] not in actions["completed"]
                   and row["vintage"] not in actions["failed"] + actions["missed"]]
    # An insufficient overlap on an already completed capture is permanent for
    # that pair. A later successful comparison cannot resolve the original gap.
    gaps = [row["vintage"] for row in report["daily"][1:] if row["compared"] != len(w.universe.PLAN)]
    action_gaps = [row["vintage"] for row in report["supplements"]
                   if row["previous"] is not None and row["compared"] != 2]
    if gaps:
        problems.append("revision_comparison")
    if action_gaps:
        problems.append("actions_revision_comparison")
    waiting = []
    if not report["first_delivery_verified"]:
        if report["daily"] or any(report["first_scheduled_session"] in status[key]
                                  for key in ("failed", "missed", "incomplete")):
            problems.append("first_scheduled_delivery")
        else:
            waiting.append("first_scheduled_delivery")
    if not report["revisions_verified"] and not gaps:
        waiting.append("revision_comparison")
    if report["revisions_verified"] and not report["launch_comparison_verified"]:
        problems.append("launch_comparison")
    if pending:
        waiting.append("rotating_actions")
    state = "ATTENTION" if problems else "WAITING" if waiting else "VERIFIED"
    return dict(status=state, scope="live" if report["pi_export_matched"] is True else "local_restore",
                problems=problems, waiting_for=waiting, pending_action_dates=pending,
                revision_gap_dates=gaps, action_revision_gap_dates=action_gaps,
                primary_review_dates=sorted(status["review"]),
                action_review_dates=sorted(actions["review"]) if actions is not None else [])


def _check_previous(previous):
    """Cross-check mutable summaries before comparing their immutable receipt history."""
    status, daily, extras = previous["status"], previous["daily"], previous["supplements"]
    by_day = {r["vintage"]: r for r in daily}
    for batch in daily:
        charged = batch["utc_day_charged"]
        b.require(type(charged) is int and charged >= batch["attempts"], "Prior daily quota below attempts")
    for item in extras:
        batch = by_day[item["vintage"]]
        total = batch["attempts"] + item["attempts"]
        b.require(item["daily_receipt_sha256"] == batch["receipt"]
                  and item["primary_and_supplement_attempts"] == total
                  and item["other_utc_day_charges"] == batch["utc_day_charged"] - total,
                  "Prior supplement does not match the daily receipt or quota")
    launch = launch_sessions(status, daily, extras)
    first, second = launch
    compared = (first["primary"] == second["primary"] == "verified"
                and second["previous"] == first["session"] and second["compared_changes"] is not None)
    revisions = len(daily) >= 2 and all(r["compared"] == len(w.universe.PLAN) for r in daily[1:])
    b.require(status["ok"] is True and previous["first_scheduled_session"] == first["session"]
              and previous["first_delivery_verified"] is (first["primary"] == "verified")
              and previous["launch_comparison_verified"] is compared and previous["revisions_verified"] is revisions
              and previous["launch_sessions"] == launch and previous["commissioning"] == commissioning(previous)
              and previous["pages_match"] is all(previous["pages"].values()),
              "Prior report contradicts its launch or commissioning evidence")


def continuity(report, path):
    """Require a fresh live restore to retain all receipts from an earlier live check."""
    b.require(path.is_file() and not path.is_symlink(), "Expected a saved live delivery report")
    raw = path.read_bytes()
    previous = json.loads(raw)
    b.require(isinstance(previous, dict) and raw == (json.dumps(previous, indent=2, sort_keys=True) + "\n").encode(),
              "Expected original verifier JSON")
    when = datetime.fromisoformat(previous["as_of"])
    b.require(previous["pi_export_matched"] is True and report["pi_export_matched"] is True
              and previous["commissioning"]["scope"] == "live"
              and when < datetime.fromisoformat(report["as_of"]), "Expected an earlier live Pi comparison")
    old, new = previous["status"], report["status"]
    for kind in ("weekly", "daily", "supplements"):
        b.require(isinstance(previous[kind], list) and all(isinstance(r, dict) for r in previous[kind]),
                  "Invalid prior receipt inventory")
    b.require(isinstance(old, dict) and isinstance(old.get("actions", {}), dict), "Invalid prior status")
    b.require(old["start"] == new["start"] and old.get("actions", {}).get("start")
              == new.get("actions", {}).get("start") and previous["comparison_sha256"] == report["comparison_sha256"]
              and previous["first_scheduled_session"] == report["first_scheduled_session"],
              "Activation date or comparison reference changed")
    b.require(old["verified"] == len(previous["daily"])
              and old["latest"] == (previous["daily"][-1]["vintage"] if previous["daily"] else None)
              and old.get("actions", {}).get("completed", {}) ==
              {r["vintage"]: r["symbol"] for r in previous["supplements"]},
              "Prior delivery report has inconsistent receipt counts")
    _check_previous(previous)
    counts = {}
    for kind in ("weekly", "daily", "supplements"):
        before, after = previous[kind], report[kind]
        b.require(len(before) <= len(after), f"Lost {kind} receipts")
        # No receipt already completed at the previous live check may silently
        # appear as new. This also detects a truncated earlier weekly inventory.
        b.require(all(datetime.fromisoformat(r["completed"]) > when for r in after[len(before):]),
                  f"Earlier report omitted {kind} receipts or history was backfilled")
        for prior, current in zip(before, after):
            prior, current = prior.copy(), current.copy()
            b.require(datetime.fromisoformat(prior["completed"]) <= when, "Future receipt in prior report")
            # UTC quota totals include later requests outside this immutable receipt.
            field = {"daily": "utc_day_charged", "supplements": "other_utc_day_charges"}.get(kind)
            if field:
                count = prior.pop(field)
                b.require(type(count) is int and 0 <= count <= current.pop(field), f"Decreased {kind} quota count")
            b.require(json.dumps(prior, sort_keys=True) == json.dumps(current, sort_keys=True),
                      f"Changed {kind} receipt or replay")
        counts[kind] = len(before)
    return dict(previous_sha256=c.sha(raw), previous_as_of=previous["as_of"], retained=counts)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare-pi", action="store_true", help="Also compare a fresh Pi export over SSH")
    parser.add_argument("--previous-live", type=Path, help="Check continuity against a saved --compare-pi report")
    args = parser.parse_args()
    if args.previous_live and not args.compare_pi:
        parser.error("--previous-live requires --compare-pi")
    report = verify(live=args.compare_pi)
    published(report)
    report["commissioning"] = commissioning(report)
    if args.previous_live:
        report["continuity"] = continuity(report, args.previous_live)
    print(json.dumps(report, indent=2, sort_keys=True))
    return {"VERIFIED": 0, "ATTENTION": 1, "WAITING": 2}[report["commissioning"]["status"]]


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (b.Failure, KeyError, OSError, ValueError, TypeError) as error:
        sys.exit(str(error) if isinstance(error, b.Failure) else "Cannot verify delivery. Check the private inputs.")
