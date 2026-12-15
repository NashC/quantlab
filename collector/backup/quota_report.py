"""Report EODHD quota and acquisition progress from read-only local evidence."""

import argparse
import json
import sqlite3
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    sys.path[:0] = [str(here), str(here.parent), str(here.parents[1] / "src")]

import audit_history
import backup
import collect
import universe

from quantlab import historian as h, historian_daily as daily, historian_window as window
from quantlab import historian_forecast as forecast, world_database, world_quality

MAINTENANCE = world_database.DEFAULT / "maintenance" / "status.json"
PROVIDER_POLICY_CEILING = 100_000
PROVIDER_BUFFER = 200
V2_SLOT_LIMIT = 500
V2_SHARED_RESERVED_UNITS_LIMIT = 80_000


def utc_stamp(value):
    stamp = datetime.fromisoformat(value)
    h.require(stamp.utcoffset() == timedelta(0), "Expected a UTC observation timestamp")
    return stamp


def scheduled_reserve(day, history):
    if day.weekday() < 5:
        return sum(count for path, count in (
            (f"days/{day}/receipt.json", len(universe.PLAN)),
            (f"actions/{day}/receipt.json", 2),
        ) if path not in history)
    saturday = day - timedelta(days=day.weekday() - 5)
    return 0 if f"weeks/{saturday}/receipt.json" in history else 6


def slot_order(path):
    # The installed v2 verifier accepts three-digit slots through 499.
    day, separator, slot = path.name.rpartition("-")
    if separator and slot.isascii() and slot.isdecimal() and len(slot) in (2, 3):
        index = int(slot)
        if 0 <= index < V2_SLOT_LIMIT and slot == f"{index:02}":
            return day, index
    raise collect.Reject("Invalid quota filename")


def report_policy(policy):
    # Use the legacy shape validator for the shared dates, tier and batch rules.
    # This is interpretation of a verified record, independent of enforcement.
    if "policy_version" not in policy:
        collect.validate_subscription(policy)
        return 1
    legacy = dict(policy)
    version = legacy.pop("policy_version")
    limit = legacy["local_limit"]
    h.require(type(version) is int and version == 2 and type(limit) is int
              and collect.DAILY_LIMIT < limit <= V2_SLOT_LIMIT, "Unsupported paid quota policy")
    legacy["local_limit"] = min(limit, 200)
    collect.validate_subscription(legacy)
    return version


def restored_slots(day, checkpoint, status, clock):
    """Use the same sealed restore index and contiguous slot checks as the archive audit."""
    h.require(checkpoint["replay_checksum"] == backup.replay_checksum(checkpoint),
              "Collector restore index checksum differs")
    calls = audit_history.reservations(checkpoint, slot_order=slot_order)
    observed = utc_stamp(checkpoint["restored"])
    h.require(observed <= clock, "Collector restore observation is in the future")
    if status and status.get("ok") is True and not (status.get("pending") or status.get("overdue")) and all(
        status.get(key) == checkpoint[key] for key in ("snapshot", "restored", "checked_all")
    ):
        candidate = utc_stamp(status["checked"])
        if observed <= candidate <= clock:
            observed = candidate

    policy_day, policy, version = None, None, None
    for day_text, policies in sorted(checkpoint.get("subscriptions", {}).items()):
        recorded_day = date.fromisoformat(day_text)
        for candidate in policies:
            candidate_version = report_policy(candidate)
            h.require(collect._active(candidate, recorded_day), "Policy differs from its recorded quota day")
            # Restore verification preserves policy order within each day.
            if recorded_day <= day and collect._active(candidate, day):
                policy_day, policy, version = recorded_day, candidate, candidate_version
    coverage = observed.date() >= day
    reserved = sum(stamp == str(day) for stamp, _ in calls.values()) if coverage else None
    remaining = None if reserved is None or policy is None else policy["local_limit"] - reserved
    h.require(remaining is None or remaining >= 0, "Restored day exceeds its observed local slot limit")
    protected = scheduled_reserve(day, checkpoint["history"]) if policy is not None else None
    available = None if remaining is None else max(0, remaining - protected)
    return {
        "observed_utc": observed.isoformat(),
        "coverage": "restored_observation" if coverage else "observation_predates_day",
        "policy_observed_utc_day": str(policy_day) if policy_day else None,
        "policy_version": version,
        "shared_reserved_units_limit": V2_SHARED_RESERVED_UNITS_LIMIT if version == 2 else None,
        "limit_slots": policy["local_limit"] if policy else None,
        "reserved_slots": reserved,
        "remaining_slots": remaining,
        "scheduled_slots_protected": protected if coverage else None,
        "available_slots_for_worldwide": available,
    }


def provider_usage(day, clock, observation, *, witnessed_paid_policy=False):
    result = {"state": "unobserved", "included_daily_limit": None, "used_units": None,
              "remaining_included_units": None, "observed_utc": None, "usage_utc_day": None,
              "configured_paid_allowance": PROVIDER_POLICY_CEILING if witnessed_paid_policy else None}
    if observation is None:
        return result
    fields = {"observed_utc", "included_daily_limit", "used_units"}
    h.require(set(observation) in (fields, fields | {"usage_utc_day"}),
              "Use a quota-only provider observation")
    observed = utc_stamp(observation["observed_utc"])
    limit, used = (observation[key] for key in ("included_daily_limit", "used_units"))
    h.require(observed <= clock and type(limit) is int and limit > 0
              and type(used) is int and used >= 0, "Invalid provider observation")
    reported_day = observation.get("usage_utc_day")
    if reported_day is None:
        h.require(observed.date() == day, "Provider usage must belong to the requested UTC day")
        state = "reporting_day_unconfirmed"
    else:
        h.require(reported_day == str(day) and observed.date() >= day,
                  "Provider usage must belong to the requested UTC day")
        state = "provided_observation"
    return dict(result, state=state, included_daily_limit=limit, used_units=used,
                remaining_included_units=max(0, limit - used) if reported_day is not None else None,
                observed_utc=observed.isoformat(), usage_utc_day=reported_day)


def next_open(day, phase):
    next_day = max(daily.FIRST, day if phase == "scheduled" else day + timedelta(days=1))
    return datetime.combine(next_day, time.min, UTC).isoformat() if next_day < daily.EXPIRES else None


def explain(run, slots, provider, clock, backup_ready):
    """Describe observed constraints without inferring unrecorded provider activity."""
    phase, worker = run["window"]["phase"], run["requests"]
    reasons = []
    if phase != "within_window":
        reasons.append("window_not_open" if phase == "scheduled" else "window_closed")
    elif date.fromisoformat(run["utc_day"]) >= daily.FIRST and not daily.window(clock):
        reasons.append("scheduled_pause")
    if slots["coverage"] == "predates_worker_update":
        reasons.append("slot_evidence_predates_worker_update")
    elif slots["remaining_slots"] == 0:
        reasons.append("local_slots_exhausted")
    elif slots["available_slots_for_worldwide"] == 0:
        reasons.append("remaining_local_slots_protected_for_scheduled_jobs")
    units = worker.get("local_requested_units")
    if (units is not None and units >= worker["local_request_limit"]) or worker["state"] == "run_limit":
        reasons.append("worldwide_call_limit_reached")
    worker_updated = worker.get("updated")
    if provider["state"] == "provided_observation" and (
        not worker_updated or utc_stamp(provider["observed_utc"]) >= utc_stamp(worker_updated)
    ):
        if provider["included_daily_limit"] < PROVIDER_POLICY_CEILING:
            reasons.append("provider_observed_limit_below_configured_allowance")
        elif PROVIDER_POLICY_CEILING - provider["used_units"] <= PROVIDER_BUFFER:
            reasons.append("provider_headroom_at_observation")
    if backup_ready is False:
        reasons.append("scheduled_backup_not_current")
    if run["storage"]["additional_archive_bytes"] <= 0:
        reasons.append("disk_or_restore_reserve_reached")
    if worker["state"] == "quota_stop" and not any(reason in reasons for reason in (
        "local_slots_exhausted", "remaining_local_slots_protected_for_scheduled_jobs",
        "worldwide_call_limit_reached", "provider_observed_limit_below_configured_allowance",
        "provider_headroom_at_observation",
    )):
        reasons.append("recorded_quota_stop_cause_unconfirmed")
    return reasons


def summarize(run, checkpoint, collector_status, observation, backup_ready):
    clock = utc_stamp(run["checked_utc"])
    day = date.fromisoformat(run["utc_day"])
    slots = restored_slots(day, checkpoint, collector_status, clock)
    requests, saved, recovered = (run[key] for key in ("requests", "saved", "recovery"))
    worker_updated = requests.get("updated")
    if (slots["coverage"] == "restored_observation" and worker_updated
            and utc_stamp(slots["observed_utc"]) < utc_stamp(worker_updated)):
        slots["coverage"] = "predates_worker_update"
    provider = provider_usage(day, clock, observation, witnessed_paid_policy=slots["limit_slots"] is not None)
    return dict(
        schema=1, utc_day=str(day), checked_utc=clock.isoformat(),
        acquisition=dict(**run["window"], worker_state=requests["state"], worker_updated_utc=worker_updated,
                         next_recurring_window_utc=next_open(day, run["window"]["phase"]),
                         observed_constraints=explain(run, slots, provider, clock, backup_ready)),
        local_reservation_slots=slots,
        provider_calls=provider,
        worldwide_call_units=dict(configured_limit=requests["local_request_limit"],
                                  locally_requested=requests.get("local_requested_units"),
                                  in_flight=requests.get("in_flight"),
                                  archived_reservation_units=requests["units_linked_to_archived_requests"],
                                  restored_reservation_units=requests["units_matched_by_restore"]),
        responses=dict(saved=saved["receipts"], archive_prefix_responses=run["archive"]["responses"],
                       replay_verified_prefix_responses=recovered.get("replay_verified_prefix"),
                       restored_prefix_responses=recovered.get("restored_prefix"), history=saved["history_endpoints"],
                       directory=saved["directory_receipts"], complete_histories=saved["complete_histories"],
                       saved_after_scheduled_close=saved["reserved_at_or_after_window_close"],
                       replay_verified=recovered.get("window_replay_verified_receipts"),
                       restored=recovered.get("window_restored_receipts")),
        scheduled_backups_ready=backup_ready,
    )


def verified_batch(path, day, maintenance, run, source):
    """Bind the day totals to the same replay-verified prefix used by the live checks."""
    quality = world_quality.read_snapshot(path)["report"]
    checkpoint = quality["checkpoint"]
    database = maintenance.get("database", {}) if maintenance else {}
    recovered = run["recovery"]
    count = checkpoint["responses"]
    clock = utc_stamp(run["checked_utc"])
    h.require(maintenance and maintenance.get("stage") == "complete" and not maintenance.get("issues")
              and timedelta(0) <= clock - utc_stamp(maintenance["finished"]) < timedelta(minutes=100)
              and quality["report_version"] == world_quality.VERSION and quality["projection_verified"] is True
              and checkpoint["vintage"] == run["vintage"] and database.get("verified") is True
              and type(count) is int and count > 0
              and count == database["responses"] == recovered["replay_verified_prefix"]
              and checkpoint["projection_key"] == database["projection_key"]
              and checkpoint["source_sha256"] == database["prefix_sha256"],
              "The quality snapshot and maintenance must identify the same current replay-verified prefix")
    start = datetime.combine(day, time.min, UTC)
    bounds = (start.isoformat(), (start + timedelta(days=1)).isoformat())
    restored_prefix = recovered["restored_prefix"]
    with forecast.archive_snapshot(source.absolute()) as db:
        endpoint = db.execute("SELECT reserved FROM responses WHERE rowid=?", [count]).fetchone()
        h.require(endpoint is not None, "Verified checkpoint receipt is missing from the source archive")
        latest_day = str(utc_stamp(endpoint[0]).date())
        replayed, histories, restored, after_close = db.execute("""
            SELECT count(*), count(*) FILTER (WHERE job GLOB 'eod *'
                OR job GLOB 'div *' OR job GLOB 'splits *'),
                count(*) FILTER (WHERE rowid<=?), count(*) FILTER (WHERE reserved>=?)
            FROM responses WHERE rowid<=? AND reserved>=? AND reserved<?
        """, [restored_prefix, run["window"]["ends"], count, *bounds]).fetchone()
    h.require(replayed == recovered["window_replay_verified_receipts"] and 0 <= histories <= replayed,
              "Independent archive counts differ from the reported replay prefix")
    outside = run["saved"]["reserved_at_or_after_window_close"]
    h.require(after_close == outside if count == run["archive"]["responses"] else after_close <= outside,
              "Independent archive count differs for responses after the scheduled close")
    if restored_prefix is not None and restored_prefix <= count:
        h.require(restored == recovered["window_restored_receipts"],
                  "Independent archive counts differ from the reported restored prefix")
    return dict(checkpoint=count, projection_key=checkpoint["projection_key"],
                source_sha256=checkpoint["source_sha256"], latest_receipt_utc_day=latest_day,
                replay_verified_responses=replayed,
                replay_verified_history_responses=histories,
                replay_verified_after_scheduled_close=after_close,
                restored_responses_within_checkpoint=restored if restored_prefix is not None else None)


def build(day, observation=None, *, quality_snapshot=None):
    checkpoint = window.read_json(backup.BASE / "collector.json")
    status = window.read_json(backup.BASE / "status.json", optional=True)
    maintenance = window.read_maintenance(MAINTENANCE)
    source = h.ROOT / f"{daily.VINTAGE}.sqlite"
    run = window.report(day, maintenance=maintenance, source=source)
    clock = utc_stamp(run["checked_utc"])
    try:
        jobs = h._backup_status(h.HOME, clock)
        most_recent_due = clock.replace(minute=35, second=0, microsecond=0)
        if clock.minute < 35:
            most_recent_due -= timedelta(hours=1)
        backup_ready = all(utc_stamp(job["checked"]) >= most_recent_due for job in jobs.values())
    except (OSError, ValueError, KeyError, TypeError):
        backup_ready = False
    result = summarize(run, checkpoint, status.get("collector") if status else None, observation,
                       backup_ready if day == clock.date() else None)
    if quality_snapshot is not None:
        result["verified_batch"] = verified_batch(quality_snapshot, day, maintenance, run, source)
    return result


def display(report):
    def value(item):
        return f"{item:,}" if type(item) is int else item if item is not None else "unknown"

    run = report["acquisition"]
    slots = report["local_reservation_slots"]
    provider = report["provider_calls"]
    units = report["worldwide_call_units"]
    responses = report["responses"]
    reasons = ", ".join(item.replace("_", " ") for item in run["observed_constraints"]) or "none observed"
    lines = [
        f"EODHD quota for {report['utc_day']} UTC",
        f"Acquisition window {run['phase'].replace('_', ' ')}. Worker state {run['worker_state']}.",
        f"Observed constraints include {reasons}." if reasons != "none observed"
        else "No constraints were observed in these records.",
        f"Local slots show {value(slots['reserved_slots'])} used of {value(slots['limit_slots'])}, "
        f"{value(slots['scheduled_slots_protected'])} protected for scheduled jobs, and "
        f"{value(slots['available_slots_for_worldwide'])} available to worldwide acquisition "
        f"as of {slots['observed_utc']}.",
        "Provider account usage is unknown without a dated observation."
        + (f" The configured paid allowance is {value(provider['configured_paid_allowance'])} calls."
           if provider["configured_paid_allowance"] is not None else "")
        if provider["state"] == "unobserved"
        else f"Provider account usage shows {value(provider['used_units'])} used of "
             f"{value(provider['included_daily_limit'])} included as of {provider['observed_utc']}."
             + (" The provider reporting date was not supplied." if provider["usage_utc_day"] is None else ""),
        f"The scheduled worker recorded {value(units['locally_requested'])} requested units of its "
        f"{value(units['configured_limit'])} limit.",
        f"For the full UTC day, {value(units['archived_reservation_units'])} units link to saved receipts "
        f"and {value(units['restored_reservation_units'])} match the verified restore.",
        f"Responses total {value(responses['saved'])} saved, {value(responses['replay_verified'])} replay verified, "
        f"{value(responses['restored'])} restored.",
    ]
    if responses["saved_after_scheduled_close"]:
        lines.append(f"{value(responses['saved_after_scheduled_close'])} saved responses were requested "
                     "after the scheduled close.")
    if slots["shared_reserved_units_limit"] is not None:
        lines.append(f"The shared policy also caps reserved call units at "
                     f"{value(slots['shared_reserved_units_limit'])} per UTC day.")
    if "verified_batch" in report:
        batch = report["verified_batch"]
        lines.append(f"Verified prefix {value(batch['checkpoint'])} contains "
                     f"{value(batch['replay_verified_responses'])} replayed responses for this UTC day.")
    if run["next_recurring_window_utc"]:
        next_window = utc_stamp(run["next_recurring_window_utc"])
        lines.append(f"Next recurring start for this report is {next_window.astimezone(collect.NY):%Y-%m-%d %H:%M %Z}.")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("day", nargs="?", type=date.fromisoformat, default=h.now().date(), metavar="UTC-DAY")
    parser.add_argument("--provider-usage", type=Path, help="Read a dated, quota-only provider observation")
    parser.add_argument("--quality-snapshot", type=Path, help="Bind the report to this replay-verified batch")
    parser.add_argument("--json", action="store_true", help="Write the structured report to stdout")
    args = parser.parse_args()
    try:
        report = build(args.day, window.read_json(args.provider_usage) if args.provider_usage else None,
                       quality_snapshot=args.quality_snapshot)
    except (backup.Failure, collect.Reject, ValueError, KeyError, TypeError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"Could not report quota ({exc})\n")
    print(json.dumps(report, indent=2, sort_keys=True) if args.json else display(report))


if __name__ == "__main__":
    main()
