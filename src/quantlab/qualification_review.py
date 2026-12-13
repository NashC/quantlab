"""Group historical evidence discrepancies by fund and date, then price each ledger separately."""

import argparse
import json
import os
from collections import defaultdict
from datetime import date
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

from quantlab.action_evidence import _sources
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.evidence_batch import reconcile
from quantlab.history import _blob, verify
from quantlab.history_events import _KNOWN_SPLITS
from quantlab.return_reconstruction import _bp

_FUNDS = ("SPY", "IEF", "BIL")


def _findings(batch, symbol):
    """Index dates once, preserving each underlying record and type of observation."""
    dates = defaultdict(list)
    for kind, report in batch["coverage"]["funds"][symbol].items():
        for conflict in report["conflicts"]:
            dates[conflict["date"]].append(dict(issue=kind + "_conflict", detail=conflict))
    for key, record in batch["records"].items():
        fund = record["funds"][symbol]
        for issue, rows in (
            ("raw_close", fund.get("raw_closes", {}).get("differences", [])),
            ("adjusted_daily", fund.get("adjusted_returns", {}).get("examples", [])),
            ("adjusted_drift", fund.get("adjusted_returns", {}).get("drift_examples", [])),
        ):
            for row in rows:
                dates[row["date"]].append(dict(issue=issue, record=key, detail=row))
        path = fund["reconstruction"]
        if isinstance(path, dict):
            for day in path["daily_gaps_over_one_bp"]:
                dates[day].append(dict(issue="economic_daily", record=key))
            peak = path["peak_relative_gap"]
            if peak and peak["over_one_bp"]:
                dates[peak["date"]].append(dict(issue="economic_peak_drift", record=key, detail=peak))
            for flag in path["source_flags"]:
                dates[flag["date"]].append(dict(issue="price_flag", record=key, detail=flag))
    return dates


def _scenario(symbol, day, ledgers, reports, key, before, after):
    """A missing event within a clean declared interval is an explicit absence."""
    missing = []
    for kind in ("dividends", "splits"):
        ledger = ledgers.get(kind)
        if not ledger or not ledger.first <= day <= ledger.through:
            missing.append(kind)
        elif reports[kind]["sources"][key]["warnings"]:
            missing.append(kind + "_review")
    if missing:
        return dict(unavailable=missing), None
    cash = ledgers["dividends"].rows.get(day, "0")
    split = ledgers["splits"].rows.get(day, "1")
    known = _KNOWN_SPLITS.get(symbol, {}).get(day)
    if known is not None and Fraction(split) != known:
        return dict(unavailable=["known_split_conflict"]), None

    return _price_terms(before, after, cash, split)


def _price_terms(before, after, cash, split):
    ratio = Fraction(split)
    prior, close = Fraction(before["close"]), Fraction(after["close"])
    adjusted = Fraction(after["adjusted_close"]) / Fraction(before["adjusted_close"])
    economic = ratio * (close + Fraction(cash)) / prior
    basis = prior - ratio * Fraction(cash)
    backward = ratio * close / basis if basis > 0 else None
    row = dict(unavailable=[], cash_usd_per_new_share=cash, new_per_old=split,
               economic_bp=_bp(economic - 1), adjusted_minus_economic_bp=_bp(adjusted - economic),
               economic_within_one_bp=abs(adjusted - economic) * 10000 <= 1,
               adjusted_minus_backward_bp=_bp(adjusted - backward) if backward is not None else None,
               backward_within_one_bp=abs(adjusted - backward) * 10000 <= 1 if backward is not None else None)
    return row, economic


def _diagnose(symbol, day, previous, bars, reports, sources):
    prior = previous.get(day)
    if prior is None:
        return dict(unavailable="outside_return_window")
    if day not in bars or prior not in bars:
        return dict(unavailable="missing_adjacent_close", previous=prior)
    before, after = bars[prior], bars[day]
    values, growth, providers = {}, [], set()
    # Keep this counterfactual separate from every observed share ledger. In
    # particular, do not borrow another record's no-split assertion.
    conditional, cash = {}, []
    splits = (funds.get(symbol, {}).get("splits") for _, funds in sources.values())
    split_reported = day in _KNOWN_SPLITS.get(symbol, {}) or any(
        day in ledger.rows for ledger in splits if ledger
    )
    for key, (provider, funds) in sources.items():
        ledgers = funds.get(symbol, {})
        values[key], factor = _scenario(symbol, day, ledgers, reports, key, before, after)
        if factor is not None:
            growth.append(factor)
            providers.add(provider)
        missing = values[key]["unavailable"]
        if not split_reported and missing in ([], ["splits"]):
            # Only compare explicit amounts, never impute an unreported dividend.
            amount = ledgers["dividends"].rows.get(day)
            if amount is not None:
                cash.append(Fraction(amount))
                if missing:
                    conditional[key], _ = _price_terms(before, after, amount, "1")
    sensitivity = (max(cash) - min(cash)) / Fraction(before["close"]) if len(cash) >= 2 else None
    # Use the exact factors, independently of the rounded display values.
    spread = max(growth) - min(growth) if len(growth) >= 2 else None
    return dict(unavailable=None, previous=prior, raw_closes=[before["close"], after["close"]],
                adjusted_closes=[before["adjusted_close"], after["adjusted_close"]],
                scenarios=values, comparable_records=len(growth), comparable_sources=sorted(providers),
                conditional_no_split=conditional,
                cash_range_bp_if_no_split=_bp(sensitivity) if sensitivity is not None else None,
                economic_range_bp=_bp(spread) if spread is not None else None,
                range_over_one_bp=spread * 10000 > 1 if spread is not None else None)


def _fund(batch, symbol, panel, previous, sources):
    reports = batch["coverage"]["funds"][symbol]
    bars = {row["date"]: row for row in panel.get("bars", [])}
    incidents = []
    for day, rows in sorted(_findings(batch, symbol).items()):
        diagnosis = _diagnose(symbol, day, previous, bars, reports, sources)
        for finding in rows:
            if finding["issue"] == "economic_daily":
                key = finding["record"]
                scenario = diagnosis.get("scenarios", {}).get(key)
                if key in diagnosis.get("conditional_no_split", {}):
                    finding["basis"] = "conditional_no_split"
                elif scenario and not scenario["unavailable"]:
                    finding["basis"] = "covered_actions"
                else:
                    finding["basis"] = "unverified_actions"
        incidents.append(dict(date=day, findings=sorted(rows, key=json_bytes), diagnosis=diagnosis))
    return dict(
        missing_price_sessions=sum(t["sessions"] for t in batch["tasks"]
                                   if t.get("symbol") == symbol and t["action"] == "obtain_paired_prices"),
        unverified_sessions={kind: sum(g["sessions"] for g in report["unverified"])
                             for kind, report in reports.items()},
        incident_dates=len(incidents),
        conditional_dates=[i["date"] for i in incidents if i["diagnosis"].get("conditional_no_split")],
        cross_source_dates=[i["date"] for i in incidents
                            if len(i["diagnosis"].get("comparable_sources", [])) >= 2],
        range_over_one_bp_dates=[i["date"] for i in incidents if i["diagnosis"].get("range_over_one_bp")],
        incidents=incidents,
    )


def review(home, snapshot, folders, *, start, through):
    """Replay the originals. Neither a close fit nor a small range can clear a blocker."""
    folders = tuple(folders)
    batch = reconcile(home, snapshot, folders, start=start, through=through, symbols=_FUNDS)
    manifest = verify(home, snapshot, current=True)
    if manifest["provider"] != "Marilux":
        raise ValueError("Use the paired Marilux study snapshot with as-traded raw prices")
    panels = json.loads(_blob(home / "history" / "objects", manifest["normalized_sha256"]))
    sources = _sources(folders, manifest["provider"])
    if {key: source for key, (source, _) in sources.items()} != batch["coverage"]["sources"]:
        raise ValueError("Evidence changed during qualification review")
    days = [day.date().isoformat() for day in xnys(start, through).sessions_in_range(start, through)]
    previous = {day: prior for prior, day in pairwise(days)}
    funds = {s: _fund(batch, s, panels.get(s, {}), previous, sources) for s in _FUNDS}
    return dict(schema=2, purpose="qualification_review", status=batch["status"], research_authorized=False,
                batch_sha256=digest(json_bytes(batch)), batch=batch, funds=funds)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--events", type=Path, action="append", required=True)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--through", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    result = review(args.home, args.snapshot, args.events, start=args.start, through=args.through)
    print(json_bytes(result).decode(), end="")
    if result["status"] != "CHECKED":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
