"""Compare consecutive closed worldwide windows using local acquisition reports."""

import argparse
import json
import sqlite3
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from quantlab import historian as h, historian_daily as daily, historian_forecast as forecast
from quantlab import historian_window as window, world_database


def summarize(report, day):
    """A matched reservation can include unsaved jobs. Never count them as receipts."""
    end = datetime.combine(day, time(20), UTC)
    checked = datetime.fromisoformat(report["checked_utc"])
    h.require(report["schema"] == window.SCHEMA and report["vintage"] == str(daily.VINTAGE)
              and report["utc_day"] == str(day) and report["window"]["phase"] == "elapsed"
              and datetime.fromisoformat(report["window"]["starts"]) == end-timedelta(hours=20)
              and datetime.fromisoformat(report["window"]["ends"]) == end
              and end <= checked < end + timedelta(hours=4),
              f"Expected a closed same-day acquisition report for {day}")
    req, saved, rec = (report[key] for key in ("requests", "saved", "recovery"))
    n = saved["receipts"]
    histories = saved["history_endpoints"]
    complete = saved["complete_histories"]
    linked = req["units_linked_to_archived_requests"]
    requested = req.get("local_requested_units")
    matched = req.get("units_matched_by_restore")
    unreserved = req.get("confirmed_unreserved_units", 0)
    h.require(requested is None or type(requested) is int and 0 <= requested <= daily.LIMIT,
              "Invalid local request count")
    h.require(type(unreserved) is int and 0 <= unreserved <= (requested or 0), "Invalid unreserved units")
    h.require(all(type(v) is int for v in (complete, histories, n, linked))
              and 0 <= complete <= histories <= n <= linked
              and histories + saved["directory_receipts"] == n, "Inconsistent receipt counts")
    counts = [rec.get(f"window_{key}_receipts") for key in ("imported", "replay_verified", "restored")]
    h.require(all(v is None or type(v) is int and 0 <= v <= n for v in counts)
              and (matched is None or type(matched) is int and 0 <= matched <= linked),
              "Invalid replay or restore counts")
    covered = all(value == n for value in counts)
    reconciled = (covered and requested == linked + unreserved and linked == matched and req.get("in_flight") == 0
                  and req.get("checkpoint_saved_receipts") == n
                  and not saved["reserved_at_or_after_window_close"])
    change = report["storage"]["change"]
    pace = saved.get("history_pace") or {}
    lag = None
    if covered and pace and rec.get("restored_checked"):
        lag = (datetime.fromisoformat(rec["restored_checked"]) -
               datetime.fromisoformat(pace["last_received"])).total_seconds()
        h.require(lag >= 0, "Restore predates the last history receipt")
    unlinked = None if requested is None else requested - linked - unreserved
    return dict(day=str(day), checked=report["checked_utc"], requests=req, saved=saved,
                local_minus_accounted_units=unlinked,
                reserved_without_receipts=linked-n, recovery=rec, reconciled=reconciled,
                restored_complete_histories=complete if covered else None,
                last_history_to_restore_check_seconds=lag, storage_change=change,
                growth_per_complete_history_bytes={
                    key: round(change[key]/complete, 2) for key in ("sqlite_bytes", "duckdb_bytes")
                    if complete and change.get(key) is not None and change["state"] == "measured"
                    and datetime.fromisoformat(change["since"]).date() == day-timedelta(days=1)
                    and datetime.fromisoformat(change["since"]).hour >= 20})


def oldest_pending(day, recovery):
    """An unknown prefix provides no confirmed coverage."""
    prefix = min(recovery.get(k) or 0 for k in
                 ("imported_prefix", "replay_verified_prefix", "restored_prefix"))
    start = datetime.combine(day, time.min, UTC)
    with forecast.archive_snapshot(h.ROOT / f"{daily.VINTAGE}.sqlite") as db:
        return db.execute("""
            SELECT min(received) FROM responses
            WHERE rowid > ? AND reserved >= ? AND reserved < ?
        """, (prefix, start.isoformat(), (start+timedelta(days=1)).isoformat())).fetchone()[0]


def report(root, through, *, expires=daily.EXPIRES, maintenance=None):
    cutoff = min(expires, daily.EXPIRES)
    h.require(daily.FIRST <= through < cutoff, "Expected a recurring window before cutoff")
    windows = []
    prior_day = daily.FIRST-timedelta(days=1)
    prior = window.read_json(root / f"acquisition-window-{prior_day}.json", optional=True)
    previous = None
    if (prior and prior.get("utc_day") == str(prior_day) and prior.get("vintage") == str(daily.VINTAGE)
            and prior["window"]["phase"] == "elapsed"
            and datetime.fromisoformat(prior["checked_utc"]).date() == prior_day):
        previous = prior["archive"]
    for offset in range((through-daily.FIRST).days+1):
        day = daily.FIRST+timedelta(days=offset)
        current = window.read_json(root / f"acquisition-window-{day}.json")
        row = summarize(current, day)
        if maintenance and not row["reconciled"]:
            # Refresh lagging coverage only. Keep the original queue, checkpoint and storage.
            fresh = window.report(day, maintenance=maintenance)
            for key in ("receipts", "history_endpoints", "complete_histories"):
                h.require(current["saved"][key] == fresh["saved"][key], "Acquisition counts changed")
            h.require(current["requests"]["units_linked_to_archived_requests"] ==
                      fresh["requests"]["units_linked_to_archived_requests"], "Reservation counts changed")
            requests = dict(current["requests"],
                            units_matched_by_restore=fresh["requests"]["units_matched_by_restore"])
            # Older installed maintenance reports omit explicit free-lookup
            # failures. Only use the original worker checkpoint for this fact.
            if "confirmed_unreserved_units" not in requests and fresh["requests"].get("confirmed_unreserved_units"):
                keys = ("updated", "local_requested_units", "checkpoint_saved_receipts", "in_flight", "state")
                h.require(requests.get("updated") and all(requests[k] == fresh["requests"][k] for k in keys),
                          "Worker checkpoint changed after window close")
                requests["confirmed_unreserved_units"] = fresh["requests"]["confirmed_unreserved_units"]
            row = summarize(dict(current, requests=requests, recovery=fresh["recovery"]), day)
            row["recovery_rechecked"] = fresh["checked_utc"]
            if row["restored_complete_histories"] is None:
                row["oldest_unverified_received"] = oldest_pending(day, fresh["recovery"])
        archive = current["archive"]
        if previous is not None:
            h.require(archive["responses"]-previous["responses"] == row["saved"]["receipts"]
                      and archive["history_responses"]-previous["history_responses"] ==
                      row["saved"]["history_endpoints"]
                      and archive["complete_trios"]-previous["complete_trios"] ==
                      row["saved"]["complete_histories"], f"Archive delta differs on {day}")
        windows.append(row)
        previous = archive
    left = archive["known_history_calls_left"]
    h.require(type(left) is int and left >= 0 and left == archive["addresses"]*3-archive["history_responses"],
              "Inconsistent remaining queue")
    plan = forecast.plan(left, current["saved"]["history_pace"],
                         first=through+timedelta(days=1), expires=cutoff)

    def rate(rows):
        saved = sum(r["saved"]["history_endpoints"] for r in rows)
        count = len(rows)
        days = plan["full_days"]
        return dict(windows=count, saved=saved, saved_per_window=round(saved/count, 2),
                    meets_target=saved >= plan["required_per_day"]*count if days else None,
                    projected_shortfall=max(0, left-saved*days//count))

    recent = windows[-2:]
    return dict(schema=1, vintage=str(daily.VINTAGE), through=str(through),
                known_remaining=left, pending_directories=archive["catalogue_pending"],
                zero_intake_days=[r["day"] for r in windows if not r["saved"]["history_endpoints"]],
                cumulative=rate(windows), recent=rate(recent),
                two_reconciled_windows_with_restored_histories=len(recent) == 2 and all(
                    r["reconciled"] and r["restored_complete_histories"] > 0 for r in recent),
                model=plan, windows=windows, research_authorized=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("through", type=date.fromisoformat)
    parser.add_argument("--reports", type=Path, default=world_database.DEFAULT / "maintenance")
    parser.add_argument("--expires", type=date.fromisoformat, default=daily.EXPIRES)
    parser.add_argument("--recheck-pending", action="store_true")
    args = parser.parse_args()
    try:
        h.require(h.now() >= datetime.combine(args.through, time(20), UTC), "Window still open")
        maintenance = None
        if args.recheck_pending:
            maintenance = window.read_maintenance(args.reports / "status.json")
            h.require(maintenance is not None, "Missing maintenance status")
        result = report(args.reports, args.through, expires=args.expires, maintenance=maintenance)
        print(json.dumps(result, indent=2, default=float))
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        parser.exit(1, f"Could not compare closed windows ({exc})\n")


if __name__ == "__main__":
    main()
