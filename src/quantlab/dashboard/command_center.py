"""Build a private offline command center from matched historical evidence and a fresh preflight."""

import argparse
import os
import re
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, DecimalException
from html import escape
from pathlib import Path

from quantlab.calendar import NEW_YORK, xnys
from quantlab.codec import digest, json_bytes
from quantlab.dashboard import ASSETS, _private_page
from quantlab.dashboard.history_audit import _check, _count
from quantlab.history_sources import _json, _read
from quantlab.pilot_actions import summarize
from quantlab.study_registration import SYMBOLS
from quantlab.study_workflow import workflow


def _capture(symbol, refresh, n):
    fund = refresh["funds"][symbol]
    missing = sum(gap["sessions"] for gap in fund["gaps"])
    same_cutoff = refresh["observed_through"] == refresh["capture_through"]
    receipt = fund["receipt"]
    if (fund["missing_sessions"] != missing or not _count(missing, refresh["capture_sessions"])
            or fund["capture_complete"] is not (same_cutoff and not missing)
            or fund["capture_complete"] and fund["closes"] != n
            or fund["timestamped"] is not (receipt is not None)):
        raise ValueError(f"Inconsistent {symbol} capture")
    if receipt is None:
        return
    cutoff = date.fromisoformat(refresh["observed_through"])
    calendar = xnys(cutoff, cutoff)
    close = calendar.session_close(cutoff)
    next_open = calendar.session_open(calendar.next_session(cutoff))
    stamps = [datetime.fromisoformat(receipt[k]) for k in ("raw_utc", "adjusted_utc")]
    if (not re.fullmatch("[0-9a-f]{64}", receipt["acquisition_sha256"])
            or receipt["time_source"] not in ("chrome", "owner")
            or any(t.utcoffset() != timedelta(0) or not close <= t < next_open for t in stamps)
            or len({t.astimezone(NEW_YORK).date() for t in stamps}) != 1):
        raise ValueError(f"Inconsistent {symbol} retrieval timestamps")


def _validate(audit, refresh, actions, impact, study, audit_sha):
    _check(audit)
    n = audit["expected_sessions"]
    for label, item in (("pilot_refresh", refresh), ("pilot_actions", actions),
                        ("price_impact", impact), ("study_workflow", study)):
        if (item["purpose"] != label or type(item["schema"]) is not int or item["schema"] != 1
                or item["start"] != audit["start"] or item["through"] != audit["through"]
                or label != "study_workflow" and item["research_authorized"] is not False):
            raise ValueError(f"Unexpected {label} report or study window")
    if (impact["audit_sha256"] != audit_sha or impact["funds"].keys() != audit["funds"].keys()
            or impact["expected_sessions"] != n or refresh["expected_sessions"] != n
            or refresh["pilot_sha256"] != audit["pilot_sha256"]
            or refresh["marilux_snapshot"] != audit["marilux_snapshot"]
            or study["pins"]["snapshot"] != audit["marilux_snapshot"]
            or study["pins"].get("evidence") != audit["issuer_sha256"]
            or impact["direction"] != "EODHD minus reference"
            or any(item["issuer_sha256"] != audit["issuer_sha256"] or set(item["funds"]) != set(SYMBOLS)
                   for item in (actions, refresh))):
        raise ValueError("Reports must identify the same audit, pilot, prices and issuer evidence")
    first, last = date.fromisoformat(audit["start"]), date.fromisoformat(audit["through"])
    cutoff = date.fromisoformat(refresh["capture_through"])
    if cutoff < last:
        raise ValueError("Requested capture ends before the study")
    calendar = xnys(first, cutoff)
    if (not calendar.is_session(cutoff) or refresh["capture_sessions"] != len(calendar.sessions_in_range(first, cutoff))
            or refresh["blockers"][:len(audit["pilot_blockers"])] != audit["pilot_blockers"]):
        raise ValueError("Inconsistent capture dates or missing pilot findings")
    days = {d.date().isoformat() for d in calendar.sessions_in_range(first, last)[1:]}
    for symbol in SYMBOLS:
        row = audit["funds"][symbol]
        fund = refresh["funds"][symbol]
        evidence = actions["funds"][symbol]
        payments = evidence["payments"]
        issues = {day: {k: item[k] for k in ("issuer", "provider", "reason")}
                  for day, item in payments["issues"].items()}
        amounts = payments["amount_differences"]
        if (not issues.keys() <= days or not amounts.keys() <= days
                or any(not all(re.fullmatch(r"[0-9]{1,38}(?:[.][0-9]{1,38})?", v[k])
                               for k in ("issuer", "provider")) for v in amounts.values())
                or any(Decimal(v["issuer"]) == Decimal(v["provider"]) for v in amounts.values())
                or "payment_issues" in row and (row["payment_issues"] != issues
                                                or row["matched_payment_dates"] != payments["matched"])
                or not _count(payments["matched"], n - 1 - len(issues))
                or len(amounts) > payments["matched"] + len(issues)):
            raise ValueError(f"Inconsistent {symbol} payment evidence")
        _capture(symbol, refresh, n)
        if (row["snapshot"] != refresh["eodhd_snapshot"] or row["snapshot"] != actions["snapshot_sha256"]
                or evidence["receipt_sha256"] != row["receipt"] or fund["returns"] != row["paired_returns"]
                or not _count(fund["closes"], n) or not _count(fund["returns"], max(0, fund["closes"] - 1))
                or refresh["status"] == "CHECKED" and (not fund["timestamped"] or not fund["capture_complete"]
                                                       or fund["returns"] != n - 1 or audit["pilot_status"] != "CHECKED")
                or not _count(evidence["splits"]["unsupported_sessions"], n - 1)
                or evidence["splits"]["expected_sessions"] != n - 1):
            raise ValueError(f"Inconsistent {symbol} evidence")
    for symbol, item in impact["funds"].items():
        row = audit["funds"][symbol]
        if (item["reference"] != row["reference"] or item["compared"] != row["compared"]
                or item["price"] is not None and row["compared"] != n
                or (item["adjusted"] is not None) != (item["reference"] == "Marilux paired"
                                                      and item["price"] is not None)):
            raise ValueError(f"Inconsistent {symbol} price comparison")
        for basis in ("price", "adjusted"):
            metrics = item[basis]
            if metrics is None:
                continue
            when = metrics["worst_daily_date"]
            worst = Decimal(metrics["worst_daily_gap_bp"])
            count = metrics["daily_gaps_over_one_bp"]
            if (not worst.is_finite() or (when is None) != (worst == 0) or when is not None and when not in days
                    or not _count(count, n - 1) or bool(count) != (worst.copy_abs() > 1)
                    or (metrics["volatility_gap_bp"] is None) != (n == 2)
                    or any(metrics[k] is None for k in ("return_gap_bp", "drawdown_gap_bp"))):
                raise ValueError(f"Inconsistent {symbol} daily impact")
    totals, status = summarize(actions["funds"], actions["source_issues"])
    prices = sum(f["price"] is not None for f in impact["funds"].values())
    comparisons = dict(price_funds=prices, incomplete_price_funds=len(impact["funds"]) - prices,
                       adjusted_funds=sum(f["adjusted"] is not None for f in impact["funds"].values()))
    if (json_bytes(impact["summary"]) != json_bytes(comparisons)
            or json_bytes(actions["summary"]) != json_bytes(totals) or actions["status"] != status
            or refresh["status"] not in ("BLOCKED", "CHECKED")
            or bool(refresh["blockers"]) != (refresh["status"] == "BLOCKED")):
        raise ValueError("Inconsistent evidence totals or status")


def _list(messages):
    return "<ul>" + "".join(f"<li>{escape(m)}</li>" for m in messages) + "</ul>" if messages else ""


def _tile(label, number, detail):
    return f"<article><small>{label}</small><strong>{number}</strong><span>{detail}</span></article>"


def _receipt_time(row, day, earliest, when, endpoints):
    completed = datetime.fromisoformat(row["completed"])
    deadline = datetime.combine(day, time(23, 50), UTC)
    if (completed.utcoffset() != timedelta(0) or not earliest <= completed < deadline or completed > when
            or not re.fullmatch("[a-f0-9]{64}", row["receipt"])
            or not _count(row["compared"], endpoints)
            or type(row["changed_fields"]) is not int or row["changed_fields"] < 0
            or row["previous"] is None and (row["compared"] or row["changed_fields"])):
        raise ValueError("Invalid launch receipt, comparison or completion time")
    return completed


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
    prior = {}
    for day, batch in daily.items():
        session = date.fromisoformat(day)
        if session.isoformat() != day or day < dates[0] or not cal.is_session(day):
            raise ValueError("Invalid daily session")
        earliest = datetime.combine(session, time(18, 15), NEW_YORK)
        stamp = _receipt_time(batch, session, earliest, when, 14)
        extra = extras.get(day)
        if extra:
            _receipt_time(extra, session, stamp, when, 2)
            if (day < actions["start"] or extra["daily_receipt_sha256"] != batch["receipt"]
                    or extra["previous"] != prior.get(extra["symbol"])):
                raise ValueError("Invalid rotating action receipt")
            prior[extra["symbol"]] = day
    pending = []
    if actions:
        pending = [day for day in daily if day >= actions["start"] and day not in extras
                   and day not in actions["failed"] + actions["missed"]]
    failed = any(status[k] for k in ("failed", "missed", "incomplete"))
    if (pending != state["pending_action_dates"] or bool(pending) != ("rotating_actions" in state["waiting_for"])
            or state["status"] != "ATTENTION" and (failed or actions and (actions["failed"] or actions["missed"]))):
        raise ValueError("Inconsistent launch failures or pending actions")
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
                   and batch["compared"] == 14 else None)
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


def delivery_checks(report):
    """Validate internal consistency before displaying a dated delivery observation."""
    state = report["commissioning"]
    live = report["pi_export_matched"] is True
    checks = {"Monitor": report["monitor_ok"], "Pages": report["pages_match"],
              "First session": report["first_delivery_verified"], "Revisions": report["revisions_verified"]}
    status = state["status"]
    daily = report["daily"]
    vintages = [row["vintage"] for row in daily]
    # Current plan compares ten price files plus dividends and splits for each of SPY and BIL.
    gaps = [row["vintage"] for row in daily[1:] if row["compared"] != 14]
    action_gaps = [row["vintage"] for row in report["supplements"]
                   if row["previous"] is not None and row["compared"] != 2]
    if (status not in ("WAITING", "VERIFIED", "ATTENTION")
            or not live and report["pi_export_matched"] is not None
            or vintages != sorted(set(vintages))
            or any(row["previous"] != previous or row["symbols"] != 10
                   for row, previous in zip(daily, [None, *vintages]))
            or gaps != state["revision_gap_dates"] or action_gaps != state["action_revision_gap_dates"]
            or status != "ATTENTION" and (gaps or action_gaps or report["coverage"] == "Attention")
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
    when = datetime.fromisoformat(report["as_of"])
    if when.tzinfo is None:
        raise ValueError("Delivery check needs a timestamp with offset")
    if "launch_sessions" in report or "launch_comparison_verified" in report:
        _check_launch(report, when)
    return when, live, checks


def _operations(report):
    if report is None:
        return "<p>No delivery report supplied. Check the Pi export, restore and monitor.</p>"
    when, live, checks = delivery_checks(report)
    state = report["commissioning"]
    status = state["status"]
    local = when.astimezone(NEW_YORK).strftime("%b %d, %Y · %H:%M %Z")
    scope = "Pi matched restore" if live else "Local restore only"
    details = "".join(f'<div>{label}<b>{"Passed" if ok else "Unconfirmed"}</b></div>'
                      for label, ok in checks.items())
    notes = [s.replace("_", " ").capitalize() for s in state["problems"] + state["waiting_for"]]
    for group in ("primary_review_dates", "action_review_dates", "pending_action_dates",
                  "revision_gap_dates", "action_revision_gap_dates"):
        if state[group]:
            notes.append(group.replace("_", " ").capitalize() + " · " + ", ".join(state[group]))
    return f"""<p>{local}<br>{scope} · <b>{status.title()}</b></p><div class="checks">{details}</div>
        <p>First scheduled close · {date.fromisoformat(report['first_scheduled_session'])}</p>{_list(notes)}"""


def _pilot(refresh, actions, n):
    cards = []
    for symbol in SYMBOLS:
        fund = refresh["funds"][symbol]
        record = actions["funds"][symbol]
        covered = n - 1 - record["splits"]["unsupported_sessions"]
        stamp = "Recorded" if fund["timestamped"] else "Missing"
        payments = record["payments"]
        notes = []
        for day, issue in sorted(payments["issues"].items()):
            provider = issue.get("provider") or "unavailable"
            issuer = issue.get("issuer") or "unavailable"
            message = f"{day} ex-date · Issuer payment {issuer} · EODHD {provider}"
            if issue.get("secondary", {}).get("supports"):
                message += f" · Marilux reports {issue['secondary']['paid']} (secondary only)"
            notes.append(message)
        amounts = payments["amount_differences"]
        if amounts:
            gaps = {d: abs(Decimal(v["issuer"]) - Decimal(v["provider"])) for d, v in sorted(amounts.items())}
            day = max(gaps, key=gaps.get)
            notes.append(f"Largest cash difference · ${gaps[day]:f} per share on {day}. "
                         "Compare original precision before attributing an error.")
        if payments["issuer_only"]:
            notes.append("Review distributions missing from EODHD.")
        if record["provider_flags"]["flagged_responses"]:
            notes.append("Inspect the flagged EODHD response.")
        if not payments["issuer_window_complete"] or payments["cash_gaps"]:
            notes.append("Obtain complete issuer cash coverage.")
        if payments["provider_only"]:
            notes.append("Review extra provider payments.")
        if record["splits"]["conflicts"]:
            notes.append("Reconcile conflicting split records.")
        details = f"<details><summary>Review actions</summary>{_list(notes)}</details>" if notes else ""
        cards.append(f"""<article><h3>{symbol}</h3><meter min="0" max="{n}" value="{fund['closes']}"
            aria-label="{symbol} paired closes"></meter><p>{fund['closes']:,} / {n:,} paired closes</p>
            <div class="checks"><div>ZIP timestamps<b>{stamp}</b></div>
            <div>Issuer split coverage<b>{covered:,} / {n-1:,}</b></div>
            <div>Payment disputes<b>{len(payments['issues']):,}</b></div>
            <div>Cash differences<b>{len(amounts):,}</b></div></div>{details}</article>""")
    return "".join(cards)


def _bp(value):
    if value is None:
        return "—"
    if not isinstance(value, str) or not re.fullmatch(r"-?\d+(?:\.\d+)?(?:E[+-]?\d{1,3})?", value):
        raise ValueError("Invalid impact value")
    number = Decimal(value)
    if number == 0:
        return "0"
    if abs(number) < Decimal("0.005"):
        return f"{number:+.2E}"
    return f"{number:+,.2f}"


def _comparison(impact, basis):
    funds = impact["funds"]
    rows = []
    for symbol, item in sorted(funds.items()):
        data = item[basis]
        if data is None:
            continue
        values = [_bp(data[key + "_gap_bp"]) for key in ("return", "drawdown", "volatility", "worst_daily")]
        when = date.fromisoformat(data["worst_daily_date"]) if data["worst_daily_date"] else "—"
        rows.append(f"""<div class="asset"><b>{symbol}</b><span>{values[0]}</span><span>{values[1]}</span>
            <span>{values[2]}</span><span>{values[3]}</span><span>{when}</span>
            <span>{data['daily_gaps_over_one_bp']:,}</span></div>""")
    missing = ", ".join(s for s, f in sorted(funds.items()) if f[basis] is None)
    unavailable = f"<p>Unavailable · {missing}</p>" if missing else ""
    return """<div class="asset labels"><span>ETF</span><span>Return</span><span>Drawdown</span>
        <span>Volatility</span><span>Worst day</span><span>Date</span>
        <span>Days &gt; 1 bp</span></div>""" + "".join(rows) + unavailable


def render(audit, refresh, actions, impact, study, operations, hashes):
    _validate(audit, refresh, actions, impact, study, hashes["audit"])
    n = audit["expected_sessions"]
    funds = audit["funds"].values()
    summary = actions["summary"]
    paired = sum(f["returns"] == n-1 for f in refresh["funds"].values())
    stamped = sum(f["timestamped"] for f in refresh["funds"].values())
    reversals = sum(f["reversals"] or 0 for f in funds)
    complete = sum(f["price"] is not None for f in impact["funds"].values())
    tiles = "".join((
        _tile("Historical rows", f"{sum(f['prices'] for f in funds):,}", f"{n*len(funds):,} expected · 10 ETFs"),
        _tile("Paired histories", f"{paired} / 3", f"{stamped} with ZIP timestamps"),
        _tile("Opposite moves", f"{reversals:,}", f"{complete} full price comparisons"),
        _tile("Payment disputes", str(summary["payment_conflicts"]), "Issuer vs EODHD · 3 ETFs"),
    ))
    checks = "".join(f"<div>{label.title()}<b>{escape(study['checks'][label])}</b></div>"
                     for label in ("qualification", "approval", "registration"))
    if study["status"] == "VERIFIED":
        checks += "<div>Result replay<b>Verified</b></div>"
    else:
        checks += "<div>Result replay<b>Not selected</b></div>"
    queue = []
    if stamped != 3 or paired != 3 or not all(f["capture_complete"] for f in refresh["funds"].values()):
        queue.append("Obtain timestamped raw and adjusted exports for SPY, IEF and BIL in one capture.")
    if summary["payment_conflicts"]:
        queue.append("Confirm disputed payments with original notices. Expand the fund cards for dates.")
    if summary["amount_differences"]:
        queue.append(f"Compare {summary['amount_differences']:,} original per-share cash differences separately from payment dates.")
    if summary["unsupported_split_sessions"]:
        queue.append(f"Verify split and no-split periods across {summary['unsupported_split_sessions']:,} uncovered fund-sessions.")
    if reversals:
        queue.append("Check official closes and corrections for opposite moves.")
    tasks = "".join(f"<li>{escape(task)}</li>" for task in queue)
    pins = {**hashes, **study["pins"]}
    identities = "".join(f"<p>{escape(k.title())} <code>{escape(v)}</code></p>" for k, v in pins.items())
    return (ASSETS / "command_center.html").read_text().format(
        css=(ASSETS / "command_center.css").read_text(), start=audit["start"], through=audit["through"],
        status=escape(study["status"].title()), tiles=tiles, checks=checks, action=escape(study["next_step"]),
        findings=_list(study["issues"]), operations=_operations(operations), tasks=tasks,
        pilot=_pilot(refresh, actions, n), cutoff=date.fromisoformat(refresh["capture_through"]),
        refresh=refresh["status"].title(), actions=actions["status"].title(), blockers=_list(refresh["blockers"]),
        price=_comparison(impact, "price"), adjusted=_comparison(impact, "adjusted"), identities=identities)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("audit", "refresh", "actions", "impact", "events", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--operations", type=Path)
    selection = parser.add_mutually_exclusive_group()
    for pin in ("release", "registration", "study"):
        selection.add_argument("--" + pin)
    args = parser.parse_args()
    try:
        target = args.out.expanduser()
        parent = target.parent.resolve(strict=True)
        home = Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")).expanduser().resolve()
        if (target.suffix.lower() != ".html" or parent.is_relative_to(home)
                or any((p / ".git").exists() for p in (parent, *parent.parents))):
            raise ValueError("Choose a new private .html file outside Git and the archive")
        data = {k: _read(getattr(args, k).expanduser()) for k in ("audit", "refresh", "actions", "impact", "operations")
                if getattr(args, k) is not None}
        reports = {k: _json(v) for k, v in data.items()}
        reports.setdefault("operations", None)
        selection = {k: getattr(args, k) for k in ("release", "registration", "study") if getattr(args, k) is not None}
        if not selection:
            selection["snapshot"] = reports["audit"]["marilux_snapshot"]
        if "study" in selection:
            selection["expected_snapshot"] = reports["audit"]["marilux_snapshot"]
        study = workflow(home, args.events, **selection)
        page = render(**reports, study=study, hashes={k: digest(v) for k, v in data.items()})
        _private_page(parent / target.name, page)
        print(f"{study['status']} · Open {(parent / target.name).as_uri()}")
    except (OSError, KeyError, TypeError, ValueError, AttributeError, DecimalException) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
