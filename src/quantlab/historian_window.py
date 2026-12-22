"""Account for one UTC acquisition window using local receipts and verification records."""

import argparse
import json
import sqlite3
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from quantlab import historian as h, historian_daily as daily, historian_forecast as forecast
from quantlab import historian_resume as resume, world_database
from quantlab.records import record

FIRST_WINDOW = daily.FIRST - timedelta(days=1)
SCHEMA = 1


def read_json(path, *, optional=False):
    h.require(not path.is_symlink(), "Unexpected report link")
    try:
        h.require(path.stat().st_size <= 16 << 20, "Expected a small checkpoint or report")
        data = h._json(path.read_bytes())
    except FileNotFoundError:
        if optional:
            return None
        raise
    h.require(isinstance(data, dict), "Expected a JSON record")
    return data


def read_maintenance(path):
    from quantlab.world_monitor import _seal

    data = read_json(path, optional=True)
    if data is not None:
        h.require(data.get("vintage") == str(daily.VINTAGE) and data.get("verification_digest") == _seal(data),
                  "Maintenance verification record differs from its checksum or vintage")
    return data


def request_checkpoint(day, start, end, local_limit):
    data = read_json(resume.BASE / f"{day}.json", optional=True)
    if data is None:
        return dict(state="missing", local_request_limit=local_limit)
    h.require(data.get("vintage") == str(daily.VINTAGE) and datetime.fromisoformat(data["starts"]) == start
              and datetime.fromisoformat(data["ends"]) == end and type(data["requested"]) is int
              and 0 <= data["requested"] <= local_limit, "Acquisition checkpoint does not match this UTC window")
    return dict(state=data["state"], updated=data["updated"], local_request_limit=local_limit,
                local_requested_units=data["requested"], confirmed_unreserved_units=data.get("unreserved_units", 0),
                checkpoint_saved_receipts=data["histories"]+data["directories"],
                in_flight=len(data.get("in_flight", [])), deferred_jobs=len(data["deferred"]),
                refusal_count=data.get("refusals"))


def receipts_and_history(db, start, end):
    """Query one UTC date through the indexed reservation timestamp."""
    bounds = (start.isoformat(), (start+timedelta(days=1)).isoformat())
    receipts = db.execute("""
        SELECT rowid,job,reserved,received,length(original_zlib),rows FROM responses
        WHERE reserved>=? AND reserved<? ORDER BY reserved
    """, bounds).fetchall()
    # An address can start on one day and acquire its third endpoint on another.
    # Count it once on the last endpoint date, including an empty saved response.
    completed, = db.execute("""
        WITH touched AS (
            SELECT DISTINCT substr(job,instr(job,' ')+1) AS address
            FROM responses WHERE reserved>=? AND reserved<?
              AND (job GLOB 'eod *' OR job GLOB 'div *' OR job GLOB 'splits *')
        )
        SELECT count(*) FROM touched
        JOIN responses p ON p.job='eod '||touched.address
        JOIN responses d ON d.job='div '||touched.address
        JOIN responses s ON s.job='splits '||touched.address
        WHERE max(p.reserved,d.reserved,s.reserved)<?
    """, (*bounds, bounds[1])).fetchone()
    groups = db.execute("SELECT jobs,completed FROM batches WHERE slot>=? AND slot<?", bounds).fetchall()
    return receipts, completed, groups, sum(r[2]>=end.isoformat() for r in receipts)


def reservation_counts(receipts, groups, restored):
    row_ids = {row[1]: row[0] for row in receipts}
    members = set()
    bound = matched = 0
    for manifest, completed in groups:
        jobs = h._json(manifest)
        h.require(isinstance(jobs, list) and 1 <= completed <= len(jobs) <= 400 and len(jobs) >= 2
                  and all(isinstance(job, str) and job.partition(" ")[0] in h.KINDS for job in jobs)
                  and len(set(jobs)) == len(jobs), "Invalid archived request group")
        saved = set(jobs[:completed])
        h.require(saved <= row_ids.keys() and not members.intersection(saved), "Unbound archived request group")
        bound += len(jobs)
        if restored is not None and all(row_ids[job] <= restored for job in saved):
            matched += len(jobs)
        members.update(saved)
    for job in row_ids.keys()-members:
        bound += 1
        if restored is not None and row_ids[job] <= restored:
            matched += 1
    return dict(units_linked_to_archived_requests=bound,
                units_matched_by_restore=matched if restored is not None else None)


def venue_sample_status(receipts, recovered):
    """Account for the first-window sample at each independently observed prefix."""
    row_ids = {row[1]: row[0] for row in receipts}
    replayed = recovered.get("replay_verified_prefix")
    restored = recovered.get("restored_prefix")
    markets = {}
    for market, code, _ in daily.VENUE_SAMPLE:
        endpoints = [f"{kind} {market} {code}" for kind in h.KINDS]
        saved = [row_ids[job] for job in endpoints if job in row_ids]
        entry = markets.setdefault(market, dict(market=market, expected_endpoints=0, saved_endpoints=0,
                                                complete_histories=0, replayed_endpoints=0 if replayed is not None else None,
                                                restored_endpoints=0 if restored is not None else None, missing=[]))
        entry["expected_endpoints"] += len(endpoints)
        entry["saved_endpoints"] += len(saved)
        entry["complete_histories"] += len(saved) == len(endpoints)
        if replayed is not None:
            entry["replayed_endpoints"] += sum(row_id <= replayed for row_id in saved)
        if restored is not None:
            entry["restored_endpoints"] += sum(row_id <= restored for row_id in saved)
        entry["missing"].extend(job for job in endpoints if job not in row_ids)
    return list(markets.values())


def recovery(maintenance, archive_count, receipts, clock):
    if maintenance is None:
        return dict(state="missing_maintenance")
    h.require(maintenance.get("vintage") == str(daily.VINTAGE), "Wrong maintenance vintage")
    database = maintenance.get("database") or {}
    audit = maintenance.get("last_verified") or {}
    finished = datetime.fromisoformat(maintenance["finished"]) if "finished" in maintenance else None
    imported = database.get("responses")
    verified = imported if database.get("verified") is True else None
    restored = (audit.get("prefix") or {}).get("responses")
    values = [n for n in (imported, restored) if n is not None]
    h.require(all(type(n) is int and 0 <= n <= archive_count for n in values),
              "Maintenance prefixes disagree with the source inventory")

    def covered(prefix):
        return sum(row[0] <= prefix for row in receipts) if prefix is not None else None

    return dict(state=maintenance.get("verification", "unverified"),
                maintenance_finished=finished.isoformat() if finished is not None else None,
                status_age_seconds=round((clock-finished).total_seconds()) if finished is not None else None,
                window_imported_receipts=covered(imported), window_replay_verified_receipts=covered(verified),
                window_restored_receipts=covered(restored), imported_prefix=imported,
                replay_verified_prefix=verified, restored_prefix=restored,
                pending_import=archive_count-imported if imported is not None else None,
                pending_restore=archive_count-restored if restored is not None else None,
                restored_checked=audit.get("checked"), restored_prefix_sha256=(audit.get("prefix") or {}).get("sha256"))


def storage_delta(previous, current):
    if previous is None:
        return dict(state="baseline_missing")
    h.require(previous.get("schema") == SCHEMA and previous.get("vintage") == current["vintage"]
              and datetime.fromisoformat(previous["checked_utc"]) < datetime.fromisoformat(current["checked_utc"])
              and previous["archive"]["responses"] <= current["archive"]["responses"],
              "Use an earlier acquisition-window report from this vintage")
    prior, here = previous["storage"], current["storage"]
    return dict(state="measured", since=previous["checked_utc"],
                **{key: here[key]-prior[key] if here[key] is not None and prior[key] is not None else None
                   for key in ("sqlite_bytes", "duckdb_bytes", "free_bytes")})


def report(day, *, maintenance=None, baseline=None, source=None, database=None):
    """Read stable local receipt metadata. Backup results are the last reported coverage."""
    h.require(FIRST_WINDOW <= day < daily.EXPIRES, "Expected a UTC date in the acquisition term")
    h.require(h.ROOT.resolve() == h.ROOT, "Unexpected archive link")
    start = datetime.combine(day, time.min, UTC)
    first_run = day == FIRST_WINDOW
    end = start+timedelta(hours=3, minutes=28) if first_run else start+timedelta(hours=20)
    local_limit = resume.MAX_REQUESTS if first_run else daily.LIMIT
    # Collect the small checkpoint before scanning SQLite. A running writer can
    # advance after either read, so keep the two measurements separate.
    checkpoint = request_checkpoint(day, start, end, local_limit)
    source = source or h.ROOT / f"{daily.VINTAGE}.sqlite"
    with forecast.archive_snapshot(source.absolute()) as db:
        archive, _ = forecast.inventory(db)
        receipts, completed, groups, outside = receipts_and_history(db, start, end)
    clock = h.now()
    histories = [row[1:] for row in receipts if row[1].partition(" ")[0] in h.KINDS]
    speed = forecast.pace(histories)
    restored = recovery(maintenance, archive["responses"], receipts, clock)
    reservations = reservation_counts(receipts, groups, restored.get("restored_prefix"))
    database = database or world_database.DEFAULT / f"world-{daily.VINTAGE}-v{world_database.SCHEMA}.duckdb"
    storage = dict(**h.capacity(h.HOME), sqlite_bytes=archive["sqlite_bytes"],
                   duckdb_bytes=database.stat().st_size if database.is_file() else None)
    first = max(daily.FIRST, clock.date()+timedelta(days=1))
    outlook = forecast.plan(archive["known_history_calls_left"], speed, first=first, expires=daily.EXPIRES)
    result = dict(schema=SCHEMA, vintage=str(daily.VINTAGE), checked_utc=clock.isoformat(), utc_day=str(day),
                  window=dict(starts=start.isoformat(), ends=end.isoformat(), phase="scheduled" if clock<start
                              else "elapsed" if clock>=end else "within_window"),
                  requests=dict(**checkpoint, **reservations),
                  saved=dict(receipts=len(receipts), history_endpoints=len(histories),
                             directory_receipts=len(receipts)-len(histories), complete_histories=completed,
                             empty_price_endpoints=sum(row[4]==0 for row in histories if row[0].startswith("eod ")),
                             empty_action_endpoints=sum(row[4]==0 for row in histories if not row[0].startswith("eod ")),
                             reserved_at_or_after_window_close=outside, history_pace=speed),
                  recovery=restored, archive=archive, storage=storage, queue=outlook, research_authorized=False,
                  notes=["Local request counts can include groups that the Pi did not reserve.",
                         "Archived reservation units omit attempts with no saved response. Restore matching is a lower bound.",
                         "The queue target counts saved history endpoints and starts at the next full UTC day.",
                         "The pace model extrapolates the observed mix and work window. Pending directories may add jobs."])
    if day == daily.FIRST:
        result["venue_sample"] = venue_sample_status(receipts, restored)
    storage["change"] = storage_delta(baseline, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("day", metavar="UTC-DAY", type=date.fromisoformat)
    parser.add_argument("--maintenance-status", type=Path,
                        default=world_database.DEFAULT / "maintenance/status.json")
    parser.add_argument("--baseline", type=Path, help="An earlier acquisition-window JSON report")
    parser.add_argument("--out", type=Path, help="Write a fresh private JSON report")
    args = parser.parse_args()
    try:
        baseline = read_json(args.baseline) if args.baseline else None
        report_data = report(args.day, maintenance=read_maintenance(args.maintenance_status), baseline=baseline)
        if args.out:
            record(args.out, report_data)
    except (ValueError, OSError, sqlite3.Error, KeyError, TypeError) as exc:
        parser.exit(1, f"Could not report acquisition window ({exc})\n")
    print(json.dumps(report_data, indent=2))


if __name__ == "__main__":
    main()
