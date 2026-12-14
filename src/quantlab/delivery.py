"""Replay a dated delivery report before presenting operational claims.

The collector and market verifier run in separate environments. This offline
check validates their report contract, without reading credentials or the Pi.
"""

import re
from datetime import UTC, date, datetime, time, timedelta

from quantlab.calendar import NEW_YORK, xnys
from quantlab.codec import json_bytes
from quantlab.history_coverage import STARTS

# Mirror collector/universe.py and collector/actions.py. The first supplement
# always covers IEF and only a completed supplement advances the rotation.
_ROTATION = ("IEF", "QQQ", "IWM", "EFA", "EEM", "TLT", "GLD", "VNQ")
_PRIMARY = {f"{s}-eod.json" for s in STARTS} | {
    f"{s}-{kind}.json" for s in ("SPY", "BIL") for kind in ("div", "splits")}
_ACTION_CALLS = 2


def _receipt_time(row, day, earliest, when, endpoints):
    completed = datetime.fromisoformat(row["completed"])
    deadline = datetime.combine(day, time(23, 50), UTC)
    if (completed.utcoffset() != timedelta(0) or not earliest <= completed < deadline or completed > when
            or type(row["compared"]) is not int or not 0 <= row["compared"] <= endpoints
            or type(row["changed_fields"]) is not int or row["changed_fields"] < 0
            or row["previous"] is None and (row["compared"] or row["changed_fields"])):
        raise ValueError("Invalid launch receipt, comparison or completion time")
    # Each endpoint has one initial attempt and at most two retries.
    if (type(row["attempts"]) is not int or not endpoints <= row["attempts"] <= 3 * endpoints
            or type(row["retries"]) is not int or row["retries"] != row["attempts"] - endpoints):
        raise ValueError("Inconsistent request or retry count")
    return completed


def _check_supplement(batch, extra):
    combined = batch["attempts"] + extra["attempts"]
    remaining = batch["utc_day_charged"] - combined
    if (type(extra["primary_and_supplement_attempts"]) is not int
            or extra["primary_and_supplement_attempts"] != combined
            or type(extra["other_utc_day_charges"]) is not int
            or remaining < 0 or extra["other_utc_day_charges"] != remaining):
        raise ValueError("Supplement and daily quota disagree")
    price = f"{extra['symbol']}-eod.json"
    if (price in batch["flags"]) != (price in extra["flags"]):
        raise ValueError("Supplement changed the copied price review flag")


def _check_launch(report, when):
    """Reconcile launch summaries against the actual primary and rotating action receipts."""
    status, state = report["status"], report["commissioning"]
    first, second = report["launch_sessions"]
    start = date.fromisoformat(status["start"])
    local = when.astimezone(NEW_YORK)
    if not start.isoformat() == status["start"] <= local.date().isoformat():
        raise ValueError("Invalid launch start")
    cal = xnys(start, local.date())
    opening = cal.date_to_session(start, direction="next")
    dates = [opening.date().isoformat(), cal.next_session(opening).date().isoformat()]
    if dates != [first["session"], second["session"]] or dates[0] != report["first_scheduled_session"]:
        raise ValueError("Unexpected launch calendar")
    daily = {r["vintage"]: r for r in report["daily"]}
    extras = {r["vintage"]: r for r in report["supplements"]}
    actions = status.get("actions")
    if (type(status["verified"]) is not int or status["verified"] != len(daily) or status["latest"] != max(daily, default=None)
            or not extras.keys() <= daily.keys() or list(extras) != sorted(extras)
            or len(extras) != len(report["supplements"])
            or {d: row["symbol"] for d, row in extras.items()} != (actions or {}).get("completed", {})):
        raise ValueError("Inconsistent launch inventory")
    if actions is not None:
        activation = date.fromisoformat(actions["start"])
        if (str(activation) != actions["start"] or not start <= activation <= local.date()
                or actions["next_symbol"] != _ROTATION[len(extras) % len(_ROTATION)]):
            raise ValueError("Invalid action start or next symbol")
    prior = {}
    rotation = 0
    for day, batch in daily.items():
        session = date.fromisoformat(day)
        if session.isoformat() != day or day < dates[0] or not cal.is_session(day):
            raise ValueError("Invalid daily session")
        earliest = datetime.combine(session, time(18, 15), NEW_YORK)
        stamp = _receipt_time(batch, session, earliest, when, len(_PRIMARY))
        if type(batch["utc_day_charged"]) is not int or batch["utc_day_charged"] < batch["attempts"]:
            raise ValueError("Daily attempts exceed charged quota")
        extra = extras.get(day)
        if extra:
            _receipt_time(extra, session, stamp, when, _ACTION_CALLS)
            if extra["symbol"] != _ROTATION[rotation % len(_ROTATION)]:
                raise ValueError("Invalid action rotation")
            _check_supplement(batch, extra)
            rotation += 1
            if (day < actions["start"] or extra["daily_receipt_sha256"] != batch["receipt"]
                    or extra["previous"] != prior.get(extra["symbol"])):
                raise ValueError("Invalid rotating action receipt")
            prior[extra["symbol"]] = day
    pending = []
    if actions:
        pending = [day for day in daily if day >= actions["start"] and day not in extras
                   and day not in actions["failed"] + actions["missed"]]
    if pending != state["pending_action_dates"]:
        raise ValueError("Inconsistent pending actions")
    for point in (first, second):
        day = point["session"]
        batch, extra = daily.get(day), extras.get(day)
        capture = next((k for k in ("missed", "failed", "incomplete") if day in status[k]),
                       "verified" if batch else "waiting")
        if not actions or day < actions["start"]:
            supplement = "inactive"
        elif not batch:
            supplement = "no_primary"
        else:
            supplement = next((k for k in ("missed", "failed") if day in actions[k]),
                              "verified" if extra else "pending")
        changes = (batch["changed_fields"] if batch and batch["previous"] is not None
                   and batch["compared"] == len(_PRIMARY) else None)
        expected = dict(session=day, primary=capture, receipt=batch["receipt"] if batch else None,
                        previous=batch["previous"] if batch else None, compared_changes=changes,
                        supplement=supplement, symbol=extra["symbol"] if extra else None,
                        supplement_receipt=extra["receipt"] if extra else None)
        if json_bytes(point) != json_bytes(expected):
            raise ValueError("Launch does not match delivery history")
    compared = (report["first_delivery_verified"] and second["previous"] == first["session"]
                and second["compared_changes"] is not None)
    if report["launch_comparison_verified"] is not compared or state["status"] == "VERIFIED" and not compared:
        raise ValueError("Inconsistent launch comparison")
    return cal


def _summary(report):
    """Validate internal consistency before displaying a dated delivery observation."""
    state = report["commissioning"]
    live = report["pi_export_matched"] is True
    checks = {"Monitor": report["monitor_ok"], "Pages": report["pages_match"],
              "First session": report["first_delivery_verified"], "Revisions": report["revisions_verified"]}
    status = state["status"]
    daily = report["daily"]
    vintages = [row["vintage"] for row in daily]
    # Current plan compares ten price files plus dividends and splits for each of SPY and BIL.
    gaps = [row["vintage"] for row in daily[1:] if row["compared"] != len(_PRIMARY)]
    action_gaps = [row["vintage"] for row in report["supplements"]
                   if row["previous"] is not None and row["compared"] != _ACTION_CALLS]
    if (status not in ("WAITING", "VERIFIED", "ATTENTION")
            or not live and report["pi_export_matched"] is not None
            or vintages != sorted(set(vintages))
            or any(row["previous"] != previous or type(row["symbols"]) is not int or row["symbols"] != len(STARTS)
                   for row, previous in zip(daily, [None, *vintages]))
            or gaps != state["revision_gap_dates"] or action_gaps != state["action_revision_gap_dates"]
            or status == "VERIFIED" and state["pending_action_dates"]
            or state["scope"] != ("live" if live else "local_restore")
            or checks["Pages"] is not (report["pages"] == {"dashboard.html": True, "health.html": True})
            or checks["First session"] is not (bool(report["daily"])
                                                and report["daily"][0]["vintage"] == report["first_scheduled_session"])
            or checks["Revisions"] is not (len(daily) >= 2 and not gaps)
            or not all(type(v) is bool for v in checks.values())
            or status != ("ATTENTION" if state["problems"] else "WAITING" if state["waiting_for"] else "VERIFIED")
            or status == "VERIFIED" and not all(checks.values())
            or status != "ATTENTION" and not (checks["Monitor"] and checks["Pages"])):
        raise ValueError("Inconsistent commissioning report")
    return live, checks


def _check_receipts(report, observed):
    seen = set()
    for kind in ("weekly", "daily", "supplements"):
        for row in report[kind]:
            receipt = row.get("receipt", "")
            if not re.fullmatch(r"[0-9a-f]{64}", receipt) or receipt in seen:
                raise ValueError(f"Missing or repeated {kind} receipt identity")
            seen.add(receipt)
    last = None
    for row in report["weekly"]:
        week = date.fromisoformat(row["vintage"])
        stamp = datetime.fromisoformat(row["completed"])
        # collector/collect.window permits Saturday 08:00 through Sunday 18:00 Eastern.
        start = datetime.combine(week, time(8), NEW_YORK)
        if (week.isoformat() != row["vintage"] or week.weekday() != 5 or stamp.tzinfo is None
                or not start <= stamp <= start + timedelta(hours=34) or stamp > observed
                or last is not None and week <= last):
            raise ValueError("Invalid weekly vintage or completion time")
        last = week


def _check_flags(rows, summary, *, rotating=False):
    reviews = {}
    for row in rows:
        allowed = ({f"{row['symbol']}-{k}.json" for k in ("eod", "div", "splits")}
                   if rotating else _PRIMARY)
        flags = row["flags"]
        if (not isinstance(flags, list) or len(flags) != len(set(flags))
                or not set(flags) <= allowed or rotating and flags != sorted(flags)):
            raise ValueError("Invalid receipt flags")
        if flags:
            reviews[row["vintage"]] = flags
    if reviews != summary.get("review", {}):
        raise ValueError("Review flags differ from receipt history")


def _check_schedule(delivery, observed, calendar):
    status = delivery["status"]
    state = delivery["commissioning"]
    # Match collector/backup/daily_quality.py at the observation time, never today's date.
    local = observed.astimezone(NEW_YORK)
    start, today = date.fromisoformat(status["start"]), local.date()
    sessions = {d.date().isoformat() for d in calendar.sessions_in_range(start, today)}
    due = sessions.copy()
    if (local.hour, local.minute) < (18, 35):
        due.discard(today.isoformat())
    complete = {r["vintage"] for r in delivery["daily"]}
    failures = set(status["failed"]) | set(status["incomplete"])
    if (any(status[k] != sorted(status[k]) for k in ("failed", "incomplete"))
            or status["expected"] != max(due, default=None) or complete & failures or not failures <= sessions
            or len(failures) != len(status["failed"]) + len(status["incomplete"])
            or status["missed"] != sorted(due - complete - failures)):
        raise ValueError("Daily summary differs from scheduled receipts")
    current = max(due | complete | failures, default=None)
    expected = next((k.upper() for k in ("failed", "incomplete", "missed", "review")
                     if current in status[k]), "CLEAR" if current else "WAITING")
    if status["status"] != expected:
        raise ValueError("Daily status differs from receipt history")

    if "actions" in status:
        actions = status["actions"]
        active = {d for d in complete if d >= actions["start"]}
        due = {d for d in active if d < today.isoformat() or (local.hour, local.minute) >= (18, 50)}
        done, failed = set(actions["completed"]), set(actions["failed"])
        if (done & failed or actions["failed"] != sorted(failed) or not (done | failed) <= active
                or actions["missed"] != sorted(due - done - failed)):
            raise ValueError("Supplement summary differs from scheduled receipts")

    waiting = []
    if (not complete and delivery["first_scheduled_session"] not in failures
            and delivery["first_scheduled_session"] not in status["missed"]):
        waiting.append("first_scheduled_delivery")
    if len(complete) < 2:
        waiting.append("revision_comparison")
    if state["pending_action_dates"]:
        waiting.append("rotating_actions")
    if state["waiting_for"] != waiting:
        raise ValueError("Waiting list differs from receipt history")


def _check_continuity(delivery, observed, live):
    prior = delivery["continuity"]
    before = datetime.fromisoformat(prior["previous_as_of"])
    if (not live or before.tzinfo is None or before >= observed
            or not re.fullmatch(r"[0-9a-f]{64}", prior["previous_sha256"])):
        raise ValueError("Invalid earlier Pi observation")
    for kind in ("weekly", "daily", "supplements"):
        kept = prior["retained"][kind]
        expected = sum(datetime.fromisoformat(r["completed"]) <= before for r in delivery[kind])
        if type(kept) is not int or kept != expected:
            raise ValueError("Inconsistent receipt continuity")


def _check_problems(report):
    """Every failure reported by market/verify_delivery.commissioning must remain visible."""
    pages = report["pages"]
    if (set(pages) != {"dashboard.html", "health.html"} or any(type(v) is not bool for v in pages.values())
            or report["coverage"] not in ("Clear", "Review", "Attention")):
        raise ValueError("Invalid published page checks or coverage")
    status, state = report["status"], report["commissioning"]
    problems = [name for name, ok in pages.items() if not ok]
    if not report["monitor_ok"]:
        problems.append("monitor")
    if report["coverage"] == "Attention":
        problems.append("coverage")
    problems.extend(k for k in ("failed", "missed", "incomplete") if status[k])
    problems.extend("actions_" + k for k in ("failed", "missed") if status.get("actions", {}).get(k))
    if state["revision_gap_dates"]:
        problems.append("revision_comparison")
    if state["action_revision_gap_dates"]:
        problems.append("actions_revision_comparison")
    if not report["first_delivery_verified"] and "first_scheduled_delivery" not in state["waiting_for"]:
        problems.append("first_scheduled_delivery")
    if report["revisions_verified"] and not report["launch_comparison_verified"]:
        problems.append("launch_comparison")
    if not isinstance(state["problems"], list) or sorted(state["problems"]) != sorted(problems):
        raise ValueError("Inconsistent commissioning problems")


def delivery_checks(report):
    """Return observation, scope and checks only for a complete and consistent report."""
    try:
        when = datetime.fromisoformat(report["as_of"])
        if when.tzinfo is None or when > datetime.now(UTC):
            raise ValueError("Delivery observation is in the future or lacks a time zone")
        if not all(re.fullmatch(r"[0-9a-f]{64}", report.get(field, ""))
                   for field in ("manifest", "snapshot", "export_sha256", "comparison_sha256")):
            raise ValueError("Supply a complete delivery report with recovery fingerprints")
        if "launch_sessions" not in report or report["status"].get("ok") is not True:
            raise ValueError("Supply the complete launch and recovery check")
        status, state = report["status"], report["commissioning"]
        if (state["primary_review_dates"] != sorted(status["review"])
                or state["action_review_dates"] != sorted(status.get("actions", {}).get("review", {}))):
            raise ValueError("Delivery summary omits or changes review dates")
        _check_receipts(report, when)
        _check_flags(report["daily"], status)
        _check_flags(report["supplements"], status.get("actions", {}), rotating=True)
        live, checks = _summary(report)
        calendar = _check_launch(report, when)
        _check_schedule(report, when, calendar)
        _check_problems(report)
        if "continuity" in report:
            _check_continuity(report, when, live)
        return when, live, checks
    except (KeyError, TypeError, IndexError, AttributeError, OverflowError) as exc:
        raise ValueError("Malformed or incomplete delivery report") from exc


def review_findings(report):
    """List each flagged file once. A rotating receipt copies its primary price file."""
    findings = []
    for row in report["daily"]:
        if row["flags"]:
            findings.append(f'{row["vintage"]} · Daily review · {", ".join(row["flags"])}')
    for row in report["supplements"]:
        flags = [name for name in row["flags"] if not name.endswith("-eod.json")]
        if flags:
            findings.append(f'{row["vintage"]} · Action review · {", ".join(flags)}')
    if report["coverage"] == "Review":
        findings.append("Review the latest ETF coverage on the market health page.")
    return findings
