"""Build a private offline command center from matched historical evidence and a fresh preflight."""

import argparse
import os
import re
from datetime import date, datetime
from decimal import Decimal
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

from quantlab.codec import digest
from quantlab.dashboard import ASSETS, _private_page
from quantlab.dashboard.history_audit import _check, _count
from quantlab.history_sources import _json, _read
from quantlab.study_registration import SYMBOLS
from quantlab.study_workflow import workflow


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
    for symbol in SYMBOLS:
        row = audit["funds"][symbol]
        fund = refresh["funds"][symbol]
        evidence = actions["funds"][symbol]
        if (row["snapshot"] != refresh["eodhd_snapshot"] or row["snapshot"] != actions["snapshot_sha256"]
                or evidence["receipt_sha256"] != row["receipt"] or fund["returns"] != row["paired_returns"]
                or type(fund["timestamped"]) is not bool or fund["timestamped"] != bool(fund["receipt"])
                or not _count(fund["closes"], n) or not _count(fund["returns"], max(0, fund["closes"] - 1))
                or type(fund["capture_complete"]) is not bool
                or refresh["status"] == "CHECKED" and (not fund["timestamped"] or not fund["capture_complete"]
                                                       or fund["returns"] != n - 1 or audit["pilot_status"] != "CHECKED")
                or "payment_issues" in row and (row["payment_issues"].keys() != evidence["payments"]["issues"].keys()
                                                or row["matched_payment_dates"] != evidence["payments"]["matched"])
                or not _count(evidence["splits"]["unsupported_sessions"], n - 1)
                or evidence["splits"]["expected_sessions"] != n - 1):
            raise ValueError(f"Inconsistent {symbol} evidence")
    for symbol, item in impact["funds"].items():
        row = audit["funds"][symbol]
        if (item["reference"] != row["reference"] or item["compared"] != row["compared"]
                or item["price"] is not None and row["compared"] != n
                or item["adjusted"] is not None and (item["reference"] != "Marilux paired"
                                                     or item["price"] is None)):
            raise ValueError(f"Inconsistent {symbol} price comparison")
        for basis in ("price", "adjusted"):
            metrics = item[basis]
            if metrics is None:
                continue
            when = metrics["worst_daily_date"]
            if ((when is None) != (Decimal(metrics["worst_daily_gap_bp"]) == 0)
                    or when is not None and not audit["start"] < when <= audit["through"]
                    or not _count(metrics["daily_gaps_over_one_bp"], n - 1)):
                raise ValueError(f"Inconsistent {symbol} daily impact")
    totals = actions["summary"]
    missing = sum(f["splits"]["unsupported_sessions"] for f in actions["funds"].values())
    disputes = sum(len(f["payments"]["issues"]) for f in actions["funds"].values())
    if (not all(type(v) is int and v >= 0 for v in totals.values())
            or totals["split_sessions"] != len(SYMBOLS) * (n - 1) or totals["unsupported_split_sessions"] != missing
            or totals["payment_conflicts"] != disputes or refresh["status"] not in ("BLOCKED", "CHECKED")
            or actions["status"] not in ("REVIEW", "CHECKED")
            or bool(refresh["blockers"]) != (refresh["status"] == "BLOCKED")
            or actions["status"] == "CHECKED" and (missing or disputes or totals["split_conflicts"])):
        raise ValueError("Inconsistent evidence totals or status")


def _list(messages):
    return "<ul>" + "".join(f"<li>{escape(m)}</li>" for m in messages) + "</ul>" if messages else ""


def _tile(label, number, detail):
    return f"<article><small>{label}</small><strong>{number}</strong><span>{detail}</span></article>"


def _operations(report):
    if report is None:
        return "<p>No delivery report supplied. Check the Pi export, restore and monitor.</p>"
    state = report["commissioning"]
    live = report["pi_export_matched"] is True
    checks = {"Monitor": report["monitor_ok"], "Pages": report["pages_match"],
              "First session": report["first_delivery_verified"], "Revisions": report["revisions_verified"]}
    status = state["status"]
    if (status not in ("WAITING", "VERIFIED", "ATTENTION")
            or state["scope"] != ("live" if live else "local_restore")
            or checks["Pages"] is not (report["pages"] == {"dashboard.html": True, "health.html": True})
            or checks["First session"] is not (bool(report["daily"])
                                                and report["daily"][0]["vintage"] == report["first_scheduled_session"])
            or checks["Revisions"] and len(report["daily"]) < 2
            or not all(type(v) is bool for v in checks.values())
            or status != ("ATTENTION" if state["problems"] else "WAITING" if state["waiting_for"] else "VERIFIED")
            or status == "VERIFIED" and not all(checks.values())
            or status != "ATTENTION" and not (checks["Monitor"] and checks["Pages"])):
        raise ValueError("Inconsistent commissioning report")
    when = datetime.fromisoformat(report["as_of"])
    if when.tzinfo is None:
        raise ValueError("Delivery check needs a timestamp with offset")
    local = when.astimezone(ZoneInfo("America/New_York")).strftime("%b %d, %Y · %H:%M %Z")
    scope = "Pi matched restore" if live else "Local restore only"
    details = "".join(f'<div>{label}<b>{"Passed" if ok else "Unconfirmed"}</b></div>'
                      for label, ok in checks.items())
    notes = [s.replace("_", " ").capitalize() for s in state["problems"] + state["waiting_for"]]
    for group in ("primary_review_dates", "action_review_dates", "revision_gap_dates", "action_revision_gap_dates"):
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
            <div>Payment disputes<b>{len(payments['issues']):,}</b></div></div>{details}</article>""")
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
            <span>{values[2]}</span><span>{values[3]}</span><span>{when}</span></div>""")
    missing = ", ".join(s for s, f in sorted(funds.items()) if f[basis] is None)
    unavailable = f"<p>Unavailable · {missing}</p>" if missing else ""
    return """<div class="asset labels"><span>ETF</span><span>Return</span><span>Drawdown</span>
        <span>Volatility</span><span>Worst day</span><span>Date</span></div>""" + "".join(rows) + unavailable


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
        study = workflow(home, args.events, **selection)
        page = render(**reports, study=study, hashes={k: digest(v) for k, v in data.items()})
        _private_page(parent / target.name, page)
        print(f"{study['status']} · Open {(parent / target.name).as_uri()}")
    except (OSError, KeyError, TypeError, ValueError, AttributeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
