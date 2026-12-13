"""Render a private, offline ten-ETF audit summary without changing qualification."""

import argparse
import os
import re
from datetime import date
from decimal import Decimal
from html import escape
from pathlib import Path

from quantlab.calendar import xnys
from quantlab.dashboard import ASSETS, _private_page
from quantlab.history_coverage import STARTS
from quantlab.history_sources import _json, _read
from quantlab.study_registration import SYMBOLS


def _count(n, maximum):
    return type(n) is int and 0 <= n <= maximum


def _label(value):
    return isinstance(value, str) and bool(value.strip())


_TIERS = ("primary_claim", "printed", "inferred", "secondary", "missing")


def _price_summary(report):
    evidence = report.get("price_evidence")
    if evidence is None:
        return ""
    flips = sum(row["reversals"] or 0 for row in report["funds"].values())
    tiers = evidence["material_by_tier"]
    points = evidence["unique_endpoints"]
    material = evidence["material_endpoints"]
    if (not _count(evidence["reversals"], flips) or evidence["reversals"] != flips
            or not _count(points, 2 * flips) or points < flips + bool(flips)
            or not _count(material, points) or not _count(evidence["both_direct"], flips)
            or not isinstance(tiers, dict) or tiers.keys() - set(_TIERS)
            or not all(_count(value, material) for value in tiers.values()) or sum(tiers.values()) != material):
        raise ValueError("Inconsistent price evidence totals")
    if not flips:
        return ""
    labels = ("Primary claims", "Printed", "Inferred", "Secondary", "Missing")
    counts = "".join(f"<span>{label} <b>{tiers.get(key, 0):,}</b></span>"
                     for key, label in zip(_TIERS, labels))
    return f"""<section class="quotes" aria-label="Evidence for opposite moves">
        <h3>Evidence for {flips:,} opposite moves</h3>
        <p>{points:,} distinct fund dates · {material:,} with close differences above half a cent</p>
        <div>{counts}</div><p>Each disputed date counts once by strongest available record.
        Direct observations cover both ends of {evidence["both_direct"]:,} of {flips:,} intervals.
        These records have not been authenticated.</p></section>"""


def _check_accounting(row, sessions):
    n = len(sessions) - 1
    issues = row["payment_issues"]
    basis = row["action_basis"]
    if (not row["pilot"] or basis not in ("BLOCKED", "ISSUER_COVERED", "CONDITIONAL")
            or not isinstance(issues, dict) or not issues.keys() <= set(sessions[1:])
            or not _count(row["matched_payment_dates"], n - len(issues))):
        raise ValueError("Inconsistent pilot payment evidence")
    if not {"payment_timing", "drift", "uncovered_split_intervals"}.intersection(row):
        return  # Original summaries did not project the accounting ledger.
    missing = row["uncovered_split_intervals"]
    if (not _count(missing, n) or (basis == "CONDITIONAL" and not missing)
            or (basis == "ISSUER_COVERED" and missing)
            or row["payment_timing"] != ("WITHHELD" if issues or basis == "BLOCKED" else "MODELED")
            or ("drift" in row) != (basis != "BLOCKED")):
        raise ValueError("Inconsistent action coverage or timing")
    if "drift" in row:
        drift = row["drift"]
        if (drift["peak_date"] not in sessions or not _count(drift["daily_flags"], n)
                or not all(re.fullmatch(r"-?\d+(?:\.\d+)?(?:E[+-]?\d{1,4})?", drift[k])
                           for k in ("peak_bp", "terminal_bp"))
                or Decimal(drift["peak_bp"]).copy_abs() < Decimal(drift["terminal_bp"]).copy_abs()):
            raise ValueError("Inconsistent accounting drift")


def _check(report):
    if (type(report["schema"]) is not int or report["schema"] != 1
            or report["purpose"] != "historical_audit" or report["research_authorized"] is not False
            or report["status"] not in ("BLOCKED", "REVIEW") or report["pilot_status"] not in ("BLOCKED", "CHECKED")
            or not isinstance(report["funds"], dict) or report["funds"].keys() != STARTS.keys()):
        raise ValueError("Expected a read-only ten-ETF audit")
    start, end = (date.fromisoformat(report[k]) for k in ("start", "through"))
    n = report["expected_sessions"]
    if (start.isoformat() != report["start"] or end.isoformat() != report["through"]
            or start < max(STARTS.values()) or start >= end or type(n) is not int or n < 2):
        raise ValueError("Inconsistent audit dates or XNYS session count")
    sessions = [d.date().isoformat() for d in xnys(start, end).sessions_in_range(start, end)]
    if len(sessions) != n or sessions[0] != report["start"] or sessions[-1] != report["through"]:
        raise ValueError("Expected a complete window between two XNYS closes")
    captures = report["captures"]
    if (not isinstance(captures, dict) or captures.keys() != {row["snapshot"] for row in report["funds"].values()}
            or not isinstance(report["pilot_blockers"], list) or not all(map(_label, report["pilot_blockers"]))
            or bool(report["pilot_blockers"]) != (report["pilot_status"] == "BLOCKED")):
        raise ValueError("Incomplete pilot or capture summary")
    for capture in captures.values():
        if (capture["status"] not in ("PASS", "BLOCKED")
                or not isinstance(capture["blockers"], list) or not all(map(_label, capture["blockers"]))
                or bool(capture["blockers"]) != (capture["status"] == "BLOCKED")):
            raise ValueError("Inconsistent capture blockers")
    blocked = (report["pilot_blockers"] or any(c["blockers"] for c in captures.values())
               or any(row["blockers"] for row in report["funds"].values()))
    if bool(blocked) != (report["status"] == "BLOCKED"):
        raise ValueError("Inconsistent qualification status")
    for symbol, row in report["funds"].items():
        if (row["pilot"] is not (symbol in SYMBOLS)
                or not all(re.fullmatch("[0-9a-f]{64}", row[k]) for k in ("snapshot", "receipt"))
                or captures[row["snapshot"]]["receipt"] != row["receipt"]
                or not isinstance(row["blockers"], list) or not all(map(_label, row["blockers"]))
                or not _label(row["next_step"]) or not _count(row["prices"], n)
                or not _count(row["compared"], row["prices"])
                or not all(_count(row[k], n) for k in ("distributions", "splits"))
                or not all(_count(row[k], max(0, row["prices"] - 1)) for k in ("economic_flags", "backward_flags"))
                or not (_count(row["paired_returns"], max(0, row["prices"] - 1))
                        if row["pilot"] else row["paired_returns"] is None)
                or row["pilot"] and report["pilot_status"] == "CHECKED" and row["paired_returns"] != n - 1):
            raise ValueError(f"Inconsistent {symbol} audit summary")
        if {"action_basis", "payment_issues", "matched_payment_dates", "payment_timing",
                "drift", "uncovered_split_intervals"}.intersection(row):
            _check_accounting(row, sessions)
        compared = row["compared"]
        if row["reference"] is None:
            if (compared or row["close_gaps"] is not None or row["reversals"] is not None
                    or row.get("extreme_ohl") is not None):
                raise ValueError(f"{symbol} comparisons need a reference")
        elif (not _label(row["reference"]) or not _count(row["close_gaps"], compared)
              or not _count(row["reversals"], max(0, compared - 1))
              or row.get("extreme_ohl") is not None and not _count(row["extreme_ohl"], compared * 3)):
            raise ValueError(f"Invalid {symbol} comparison counts")


def _num(n):
    return "—" if n is None else f"{n:,}"


def _row(symbol, row, n, largest):
    compared = row["compared"]
    gaps, flips, cash = row["close_gaps"], row["reversals"], row["economic_flags"]
    conflict = bool(gaps or flips)
    if not compared:
        confidence, color = "Missing", "muted"
    elif compared < n:
        confidence, color = "Partial", "caution"
    elif conflict:
        confidence, color = "Disputed", "bad"
    else:
        confidence, color = "Aligned", "good"
    width = 100 * (gaps or 0) / max(1, largest)
    categories = " ".join(key for key, flag in (("pilot", row["pilot"]), ("partial", compared < n),
                                                ("disputed", conflict), ("cash", cash)) if flag)
    return f"""<a href="#{symbol}" class="fund" data-group="{categories}" data-gap="{gaps if compared else -1}"
        data-flip="{flips if compared else -1}" data-cash="{cash}" data-coverage="{compared}"
        aria-label="{symbol}, {confidence} close evidence, {compared:,} compared, {_num(gaps)} close gaps,
        {_num(flips)} opposite moves, {cash:,} cash flags">
        <strong>{symbol}</strong><span>{compared:,}</span>
        <span class="scale"><i aria-hidden="true" style="--share:{width:.4f}%"></i>{_num(gaps)}</span>
        <span>{_num(flips)}</span><span>{cash:,}</span><span class="{color}">{confidence}</span>
        </a>"""


def _issues(blockers):
    return "<ul>" + "".join(f"<li>{escape(item)}</li>" for item in blockers) + "</ul>"


def _scopes(report):
    groups = [("Pilot", report["pilot_blockers"])]
    for key, capture in sorted(report["captures"].items()):
        symbols = sorted(s for s, row in report["funds"].items() if row["snapshot"] == key)
        groups.append(("EODHD · " + ", ".join(symbols), capture["blockers"]))
    return "".join(f"<div><h3>{name}</h3>{_issues(items) if items else '<p>No listed blockers.</p>'}</div>"
                   for name, items in groups)


def _drift_bp(text):
    value = Decimal(text)
    rounded = f"{value:+.2f}"
    # Preserve the distinction between a breach and an exact 1 bp observation.
    if Decimal(rounded).copy_abs() == 1 and value.copy_abs() != 1:
        return f"{value:+} bp"
    return rounded + " bp"


def _panel(symbol, row, n):
    blockers = row["blockers"]
    issues = _issues(blockers[:3]) if blockers else "<p>No fund blockers listed. Study approval is separate.</p>"
    if len(blockers) > 3:
        issues += (f'<details><summary>{len(blockers) - 3} additional findings</summary>'
                   f'{_issues(blockers[3:])}</details>')
    reference = escape(row["reference"] or "No reference")
    paired = (f'{row["paired_returns"]:,} / {n - 1:,}' if row["pilot"] else "Outside pilot")
    field_counts = (
        ("EODHD prices", f'{row["prices"]:,} / {n:,}'),
        ("Reference", reference),
        ("Closes compared", f'{row["compared"]:,} / {n:,}'),
        ("Paired adjusted returns", paired),
        ("Close gaps over 1 bp", _num(row["close_gaps"])),
        ("Opposite price moves", _num(row["reversals"])),
        ("Open, high or low gaps over 10%", _num(row.get("extreme_ohl"))),
        ("Distributions / splits", f'{row["distributions"]:,} / {row["splits"]:,}'),
        ("Cash return flags", _num(row["economic_flags"])),
        ("Backward adjustment flags", _num(row["backward_flags"])),
    )
    if "action_basis" in row:
        matched = row["matched_payment_dates"]
        unresolved = len(row["payment_issues"])
        field_counts += (
            ("Issuer action coverage", row["action_basis"].replace("_", " ").title()),
            ("Payment dates matched", f"{matched:,} / {matched + unresolved:,}" if matched + unresolved else "—"),
        )
        if "payment_timing" in row:
            field_counts += (
                ("Payment timing", row["payment_timing"].title()),
                ("Intervals without split evidence", _num(row["uncovered_split_intervals"])),
            )
        if "drift" in row:
            drift = row["drift"]
            field_counts += (
                ("Issuer cash return flags", _num(drift["daily_flags"])),
                ("Peak cumulative drift", _drift_bp(drift["peak_bp"])),
                ("Peak date", drift["peak_date"]),
                ("Ending cumulative drift", _drift_bp(drift["terminal_bp"])),
            )
    facts = "".join(f"<dt>{key}</dt><dd>{value}</dd>" for key, value in field_counts)
    return f"""<article class="detail" id="{symbol}" tabindex="-1" aria-labelledby="{symbol}-title">
        <div class="bar"><h2 id="{symbol}-title">{symbol} evidence</h2>
        <span class="badge">{'Pilot' if row["pilot"] else 'Outside pilot'}</span></div>
        <div class="next"><h3>Next step</h3><p>{escape(row["next_step"])}</p></div>
        <h3>Qualification blockers · {len(blockers)}</h3>{issues}
        <dl>{facts}</dl>
        <details><summary>Source identifiers</summary><p>EODHD snapshot</p><code>{row["snapshot"]}</code>
        <p>Receipt</p><code>{row["receipt"]}</code></details>
        <a class="back" href="#matrix">↑ All funds</a></article>"""


def render_history_audit(report):
    """Project only the documented fields. Never pass the input JSON to the browser."""
    try:
        _check(report)
        evidence = _price_summary(report)
    except (KeyError, TypeError, OverflowError) as exc:
        raise ValueError("Invalid historical audit") from exc
    n = report["expected_sessions"]
    # A named reference can have zero usable overlap. Keep that distinct from a measured zero.
    funds = {symbol: row if row["compared"] else dict(row, close_gaps=None, reversals=None, extreme_ohl=None)
             for symbol, row in report["funds"].items()}
    total = n * len(funds)

    def count(key):
        return sum(row[key] or 0 for row in funds.values())

    compared = count("compared")
    cards = (
        ("EODHD prices", count("prices"), f"{total:,} expected rows"),
        ("Closes compared", compared, f"{total - compared:,} without a comparison"),
        ("Close gaps over 1 bp", count("close_gaps") if compared else None,
         f'{_num(count("reversals") if compared else None)} opposite price moves'),
        ("Cash return flags", count("economic_flags"), f'{count("backward_flags"):,} under backward adjustment'),
    )
    metrics = "".join(f'<div class="metric"><span class="metric-label">{label}</span>'
                      f'<strong>{_num(number)}</strong><small>{note}</small></div>'
                      for label, number, note in cards)
    largest = max(row["close_gaps"] or 0 for row in funds.values())
    symbols = sorted(funds)
    template = (ASSETS / "history_audit.html").read_text()
    return template.format(
        css="\n".join((ASSETS / name).read_text() for name in ("style.css", "history_audit.css")),
        script=(ASSETS / "history_audit.js").read_text(), metrics=metrics, start=report["start"],
        end=report["through"], sessions=f"{n:,}", status=report["status"].title(),
        pilot=report["pilot_status"].lower(), scopes=_scopes(report), evidence=evidence,
        receipts="1 receipt" if len(report["captures"]) == 1 else f'{len(report["captures"])} receipts',
        rows="".join(_row(s, funds[s], n, largest) for s in symbols),
        panels="".join(_panel(s, funds[s], n) for s in symbols),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        target = args.out.expanduser()
        parent = target.parent.resolve(strict=True)
        home = Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")).expanduser().resolve()
        if (target.suffix.lower() != ".html" or parent.is_relative_to(home)
                or any((p / ".git").exists() for p in (parent, *parent.parents))):
            raise ValueError("Choose a new private .html file outside Git and the archive")
        report = _json(_read(args.input.expanduser()))
        _private_page(parent / target.name, render_history_audit(report))
        print(f"{report['status']} · Open {(parent / target.name).as_uri()}")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
