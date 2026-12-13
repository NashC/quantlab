"""Reconcile one fiscal year's per-share totals without inferring missing payments."""

import json
import re
from datetime import date, timedelta
from decimal import Context, Decimal, localcontext

from quantlab import action_corrections
from quantlab.calendar import xnys
from quantlab.history import _blob
from quantlab.history_sources import state_street_cash


def _compare(panel, receipt, workbook, first, last, filed):
    def cash(rows):
        return {r["date"]: Decimal(r["amount"]) for r in rows if first <= r["date"] <= last}

    original = cash(panel["dividends"])
    scenario = cash(receipt["effective_actions"]["dividends"])
    issuer = {d: v for d, v in workbook.items() if first <= d <= last}
    if not issuer:
        raise ValueError("No issuer rows for the selected fund and fiscal year")
    # Per-share amounts before a split cannot be added to later amounts in new units.
    positive = set(original) | set(scenario) | {day for day, amount in issuer.items() if amount}
    splits = {r["date"] for data in (panel, receipt["effective_actions"]) for r in data["splits"]}
    splits.update(r["date"] for r in receipt["entries"] if r["kind"] == "split")
    if positive and any(min(positive) < day <= last for day in splits):
        raise ValueError("Check the share basis before summing payments across a possible split")
    totals = {name: sum(rows.values(), Decimal(0)) for name, rows in (
        ("original", original), ("scenario", scenario), ("issuer", issuer))}
    fits = {label: abs(total - filed) <= Decimal("0.005") for label, total in totals.items()}
    dates = []
    for day in sorted(positive | issuer.keys()):
        observed = issuer.get(day)
        adjusted = scenario.get(day)
        if observed is None:
            match = "MISSING_ISSUER_ROW"
        elif observed == (adjusted or 0):
            match = "EXACT"
        elif adjusted and observed and abs(observed - adjusted) <= Decimal("0.0005"):
            match = "WITHIN_HALF_MILL"
        else:
            match = "DIFFERENT"
        dates.append(dict(date=day, original=original.get(day), scenario=adjusted, issuer=observed,
                          scenario_vs_issuer=match))
    return dict(totals=totals, within_half_cent=fits, dates=dates)


def audit(home, key, workbook_sha256, fiscal_end, filed_total):
    if not re.fullmatch(r"[0-9]{1,10}\.[0-9]{2}", filed_total):
        raise ValueError("Expected a nonnegative filed total to cents")
    if (fiscal_end + timedelta(days=1)).day != 1:
        raise ValueError("Expected a fiscal month end")
    following = fiscal_end + timedelta(days=1)
    first = following.replace(year=following.year - 1)
    receipt = action_corrections.replay(home, key)
    symbol = receipt["symbol"]
    objects = home / "history" / "objects"
    panel = json.loads(_blob(objects, receipt["normalized_sha256"]))[symbol]
    sessions = xnys(first, fiscal_end).sessions_in_range(first, fiscal_end)
    if (panel["bars"][0]["date"] > sessions[0].date().isoformat()
            or panel["bars"][-1]["date"] < sessions[-1].date().isoformat()):
        raise ValueError("Capture does not span the fiscal year")
    left, right = first.isoformat(), fiscal_end.isoformat()
    rows = [r for r in receipt["entries"] if r["kind"] == "cash" and left <= r["date"] <= right]
    if not rows or any(not any(doc["type"] == "issuer" and doc["sha256"] == workbook_sha256
                               for doc in r["sources"]) for r in rows):
        raise ValueError("Require the same issuer workbook on all selected cash decisions")
    with localcontext(Context(prec=96)):
        workbook = state_street_cash(_blob(objects, workbook_sha256), symbols=[symbol], components={})[symbol]
        comparison = _compare(panel, receipt, workbook, left, right, Decimal(filed_total))
    return dict(schema=1, purpose="distribution_audit", status="REVIEW", research_authorized=False,
                correction_sha256=key, workbook_sha256=workbook_sha256, symbol=symbol,
                first=left, through=right, transcribed_filed_total=filed_total,
                open_dates=[r["date"] for r in rows if r["status"] == "OPEN"], **comparison)
