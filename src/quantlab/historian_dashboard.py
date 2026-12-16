"""Read-only EODHD operations dashboard for the current UTC window."""
import argparse
import json
import sqlite3
from datetime import date, datetime, timedelta

from quantlab import historian as h, historian_daily as daily, historian_forecast as forecast
from quantlab import historian_pace as pace, historian_resume as resume, historian_uptime as uptime
from quantlab import historian_window as window, world_database


def outlook(current, closed):
    """Use only elapsed windows for realized pace, including zero-intake days."""
    queue = current["queue"]
    remaining = current["archive"]["known_history_calls_left"]
    result = {}
    for label, rows in (("recent", closed[-2:]), ("cumulative", closed)):
        if not rows:
            continue
        rate = sum(rows) // len(rows)
        scenario = forecast.timeline(remaining, min(rate, queue["requested_daily_cap"]),
                                     date.fromisoformat(queue["first_full_utc_day"]),
                                     date.fromisoformat(queue["exclusive_cutoff"]))
        result[label] = dict(windows=len(rows), **scenario)
    return result


def coverage(db, current):
    """Count all three endpoints through each published prefix, including cross-day sets."""
    total = current["archive"]["responses"]
    h.require(db.execute("SELECT count(*) FROM responses").fetchone()[0] == total,
              "Archive advanced during read. Retry the dashboard.")
    rec = current["recovery"]
    prefixes = [total, rec.get("imported_prefix"), rec.get("replay_verified_prefix"),
                rec.get("restored_prefix")]
    # Restore credit requires the same receipts to have passed replay and import.
    prefixes[-1] = min(prefixes) if None not in prefixes else None
    names = ("saved", "imported", "replayed", "restored_and_replayed")
    sets = db.execute("""
        SELECT count(*), count(*) FILTER (WHERE last_id<=?),
               count(*) FILTER (WHERE last_id<=?), count(*) FILTER (WHERE last_id<=?)
        FROM (SELECT max(rowid) last_id FROM responses WHERE rowid<=? AND
              (job GLOB 'eod *' OR job GLOB 'div *' OR job GLOB 'splits *')
              GROUP BY substr(job,instr(job,' ')+1) HAVING count(*)=3)
    """, (*prefixes[1:], total)).fetchone()
    h.require(sets[0] == current["archive"]["complete_trios"], "History counts disagree")
    oldest = None
    if (prefixes[-1] or 0) < total:
        oldest, = db.execute("SELECT received FROM responses WHERE rowid=?",
                             ((prefixes[-1] or 0)+1,)).fetchone()
    lag = None
    if oldest:
        lag = round((datetime.fromisoformat(current["checked_utc"]) -
                     datetime.fromisoformat(oldest)).total_seconds())
        h.require(lag >= 0, "Pending receipt is in the future")
    return dict(pending_seconds=lag, awaiting_full_coverage=total - (prefixes[-1] or 0),
                trios={k: v if p is not None else None for k, v, p in zip(names, sets, prefixes)},
                oldest_without_confirmed_coverage=oldest)


def dashboard():
    day = h.now().date()
    root = world_database.DEFAULT / "maintenance"
    current = window.report(day, maintenance=window.read_maintenance(root / "status.json"))
    timing = uptime.report(day)
    req = current["requests"]
    worker = window.read_json(resume.BASE / f"{day}.json", optional=True) or {}
    h.require(day == h.now().date() and timing["saved"] == current["saved"]["receipts"]
              and req.get("updated") == worker.get("updated"),
              "Window advanced during read. Retry the dashboard.")
    with forecast.archive_snapshot(h.ROOT / f"{daily.VINTAGE}.sqlite") as db:
        evidence = coverage(db, current)
    try:
        resume.ensure_ready(h.now())
        readiness = "passed"
    except (ValueError, OSError, KeyError, TypeError) as exc:
        readiness = str(exc) if type(exc) is ValueError else "backup or space check unavailable"
    closed = []
    prior = day - timedelta(days=1)
    missing = False
    if prior >= daily.FIRST:
        try:
            past = pace.report(root, prior)
            closed = [item["saved"]["history_endpoints"] for item in past["windows"]]
        except FileNotFoundError:
            missing = True  # a missing report is not a zero day
    # A group started before close may still commit after 20:00 UTC.
    unsettled = bool(req.get("in_flight")) and current["window"]["phase"] == "elapsed"
    if current["window"]["phase"] == "elapsed" and not missing and not unsettled:
        closed.append(current["saved"]["history_endpoints"])
    speed = timing["saved_per_transfer_hour"]
    target = current["queue"]["required_per_day"]
    hours = None
    if speed and target is not None and current["queue"]["at_observed_pace"] and not current["saved"]["directory_receipts"]:
        hours = round(target / speed, 2)
    return dict(window=current, timing=timing, coverage=evidence, readiness=readiness,
                transfer_hours_needed_per_day=hours,
                last_reason=worker.get("reason_code"), realized=outlook(current, closed),
                missing_closed_report=missing, unsettled_close=unsettled, research_authorized=False)


def display(data):
    current = data["window"]
    req, rec, saved, arc, queue = (current[k] for k in ("requests", "recovery", "saved", "archive", "queue"))
    timing = data["timing"]
    def fmt(n):
        return "unknown" if n is None else f"{n:,}"
    used = req.get("local_requested_units")
    limit = req["local_request_limit"]
    percent = f" ({100*used/limit:.1f}%)" if used is not None else ""
    lag = data["coverage"]["pending_seconds"]
    age = f"{lag/3600:.2f} hours" if lag is not None else "none"
    lines = [
        f"EODHD  {current['checked_utc']}  {current['window']['phase']}",
        f"Worker  {req['state']}  {data['last_reason'] or ''}  as of {req.get('updated') or 'unknown'}",
        f"Space and backup check  {data['readiness']}",
        f"Local requests  {fmt(used)} / {limit:,}{percent}    In flight  {fmt(req.get('in_flight'))}    Provider usage unknown",
        f"Today  {saved['history_endpoints']:,} history responses    {saved['complete_histories']:,} new trios",
        f"Per hour  {fmt(timing['saved_per_transfer_hour'])} transferring    {fmt(timing['saved_per_elapsed_hour'])} elapsed",
        "Hours  " + "    ".join(f"{k} {v/3600:.2f}" for k, v in timing["seconds"].items()),
        f"Archive  {arc['responses']:,} receipts    Maintenance as of {rec.get('maintenance_finished') or 'unknown'}",
        "Prefixes  " + "    ".join(f"{key} {fmt(rec.get(key+'_prefix'))}" for key in ("imported", "replay_verified", "restored")),
        "Trios  " + "    ".join(f"{k} {fmt(v)}" for k,v in data["coverage"]["trios"].items()),
        f"Awaiting restore proof  {fmt(rec.get('pending_restore'))}    Oldest without full coverage  {age}",
        f"Queue  {arc['known_history_calls_left']:,} known endpoints    {arc['catalogue_pending']} pending directories",
        f"Target  {fmt(queue['required_per_day'])} per day over {queue['full_days']} full days before {queue['exclusive_cutoff']}",
    ]
    lines.append(f"Awaiting combined import, replay and restore proof  {fmt(data['coverage']['awaiting_full_coverage'])}")
    if data["unsettled_close"]:
        lines.append("Today's closed window is excluded from realized pace while a dispatch remains unresolved.")
    if data["transfer_hours_needed_per_day"] is not None:
        lines.append(f"Daily transfer hours needed at today's speed  {data['transfer_hours_needed_per_day']:.2f}")
    if not data["realized"]:
        lines.append("Realized pace unavailable  " + ("missing closed report" if data["missing_closed_report"] else "no closed windows"))
    for label, row in [*data["realized"].items(), ("At cap", queue["at_cap"])]:
        basis = f" (days {row['windows']})" if "windows" in row else " (scenario)"
        finish = row["last_utc_day_if_within_policy"] or ("outside term" if row["calls_left_at_expiry"] else "complete")
        lines.append(f"{label}{basis}  {row['responses_per_day']:,}/day    Finish {finish}    Shortfall {row['calls_left_at_expiry']:,}")
    lines.append("Realized rates use closed days only, rounded down. The cap assumes each request yields a saved endpoint.")
    lines.append("Counts include empty responses. Maintenance restore evidence can lag backup checks.")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        data = dashboard()
        print(json.dumps(data, indent=2) if args.json else display(data))
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error) as exc:
        parser.exit(1, f"Dashboard unavailable. {exc}\n")
