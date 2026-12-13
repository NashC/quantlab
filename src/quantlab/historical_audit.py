"""Offline study qualification and ten-ETF cross-check, retaining separate capture identities."""

import argparse
import json
import os
from datetime import date
from pathlib import Path

from quantlab.action_accounting import audit as account
from quantlab.codec import digest, json_bytes
from quantlab.price_evidence import reconcile_bytes
from quantlab.eodhd_history import process
from quantlab.historical_pilot import review_pilot
from quantlab.history import _blob, verify
from quantlab.history_compare import diagnose_snapshot
from quantlab.history_coverage import STARTS
from quantlab.history_inventory import _replay
from quantlab.history_qualification import _block_repeated_series, qualify


def _extra(home, batch, key, issuer, pilot, start, through):
    delivery = process(home, batch)
    plan = delivery["plan"]
    if delivery["status"] not in {"COLLECTED", "REVIEW"} or plan["first"] != str(start) or plan["through"] != str(through):
        raise ValueError("Expected a complete delivery for the same study window")
    result = qualify(home, key, evidence=issuer, symbols=plan["symbols"], start=start, through=through)
    manifest = result["current_assessment"]
    if (manifest["provider"] != "EODHD" or manifest["through"] != plan["through"]
            or len(manifest["sources"]) != 1
            or manifest["sources"][0]["files"].get("receipt.json") != delivery["receipt_sha256"]
            or manifest["normalized_sha256"] != delivery["normalized_sha256"]
            or result["independent_events"]["evidence_sha256"] != pilot["issuer_sha256"]
            or plan["sessions_sha256"] != pilot["delivery"]["plan"]["sessions_sha256"]):
        raise ValueError("Mismatched receipt, snapshot, issuer or calendar")
    return delivery, result


def _fund(symbol, key, delivery, qualification, report, label, pilot):
    item = report["funds"][symbol]
    prices = item["coverage"]["candidate"]["usable_sessions"]
    adjustments, closes = item["adjustments"], item["closes"]
    expected = delivery["plan"]["sessions_per_symbol"]
    if (item["expected_sessions"] != expected or item["sessions_sha256"] != delivery["plan"]["sessions_sha256"]
            or report["candidate"]["normalized_sha256"] != delivery["normalized_sha256"]
            or adjustments is None):
        raise ValueError("Inconsistent diagnostic scope")
    compared = closes["compared"] if closes else 0
    reversals = closes["price_returns"]["direction_flips"] if closes else None
    issues = qualification["funds"][symbol]["blockers"].copy()
    events = qualification["independent_events"]["funds"][symbol]
    issues.extend(events["issues"])
    if prices < expected or adjustments["checked"] != expected - 1 or adjustments["unchecked_actions"]:
        issues.append("Incomplete price or corporate-action intervals")
    if compared < expected:
        issues.append("Incomplete second-source closing prices")
    if closes and (closes["over_one_bp"] or reversals or closes["extreme_ohl"]):
        issues.append("Price sources disagree")
    if item.get("possible_reimport"):
        issues.append("Possible price reimport")
    overlap = pilot["overlap"].get(symbol)
    if overlap:
        batch = pilot["marilux_review"]["batch"]
        primary = batch["records"][pilot["issuer_sha256"]]["funds"][symbol]
        issues.extend("Marilux · " + reason for reason in primary["blockers"])
        for kind, record in batch["coverage"]["funds"][symbol].items():
            if record["conflicts"]:
                issues.append(f'{len(record["conflicts"])} differences in reported {kind}')
        if overlap["returns"] != expected - 1:
            issues.append("Incomplete paired adjusted returns")
        if overlap["daily_flags"] or overlap["drift_flags"]:
            issues.append(f'{overlap["daily_flags"]} adjusted daily flags and {overlap["drift_flags"]} drift flags')
    if prices != expected:
        step = "Recover missing or invalid EODHD sessions and replay the receipt."
    elif overlap and (overlap["returns"] != expected - 1 or "Actual retrieval time unknown" in primary["blockers"]):
        step = "Obtain timestamped paired Marilux raw and adjusted files covering the study window."
    elif reversals:
        step = "Verify both closes for each opposite move against dated exchange records."
    elif compared < expected:
        step = f"Obtain an independent closing price for each of the {expected - compared:,} uncovered sessions."
    elif closes["over_one_bp"]:
        step = "Reconcile price differences using the same close definition and share units."
    elif not events["splits_verified"]:
        step = "Obtain an independent split history including explicit periods with no splits."
    else:
        step = "Review action evidence, share units and remaining qualification findings."
    return dict(snapshot=key, receipt=delivery["receipt_sha256"], reference=label, pilot=overlap is not None,
                paired_returns=overlap["returns"] if overlap else None, blockers=list(dict.fromkeys(issues)),
                next_step=step, **price_summary(item))


def price_summary(item):
    """Fields derived solely from the replayable price diagnostics."""
    adjustments, closes = item["adjustments"], item["closes"]
    return dict(prices=item["coverage"]["candidate"]["usable_sessions"],
                distributions=adjustments["dividends"], splits=adjustments["splits"],
                compared=closes["compared"] if closes else 0, close_gaps=closes["over_one_bp"] if closes else None,
                extreme_ohl=closes["extreme_ohl"] if closes and closes["ohl_compared"] else None,
                reversals=closes["price_returns"]["direction_flips"] if closes else None,
                economic_flags=adjustments["economic_gaps_over_one_bp"],
                backward_flags=adjustments["backward_gaps_over_one_bp"], diagnostic_sha256=digest(json_bytes(item)))


def audit(home, pilot, extra, marilux_snapshot, issuer, start, through, inventory=None,
          gld_workbook=None, gld_sha256=None, quotes=None, additional=None):
    """Replay all sources. Raw-only inventory may explain a gap but cannot fill a study row."""
    if (gld_workbook is None) != (gld_sha256 is None):
        raise ValueError("Supply both GLD workbook and digest")
    result = review_pilot(home, *pilot, marilux_snapshot, issuer, start=start, through=through)
    plan = result["delivery"]["plan"]
    primary = verify(home, marilux_snapshot, current=True)
    paired = {symbol for source in primary["sources"] for symbol in source["symbols"]}
    staged = set()
    if inventory:
        _, manifest, _, _ = _replay(home, inventory, None)
        staged = {symbol for symbol, r in manifest["funds"].items() if r["raw"]}
    funds, captures, diagnostics, histories = {}, {}, [], {}
    for batch, key in [pilot, *extra]:
        if key in captures:
            raise ValueError("Repeated snapshot")
        if key == pilot[1]:
            delivery, qualification = result["delivery"], result["eodhd_qualification"]
        else:
            delivery, qualification = _extra(home, batch, key, issuer, result, start, through)
        captures[key] = dict(receipt=delivery["receipt_sha256"], status=qualification["status"],
                             blockers=qualification["blockers"], retrieval_days=delivery["retrieval_days"])
        # Qualification checks duplicate histories within a capture. A copied series
        # can also straddle deliveries, even when every receipt is individually valid.
        panels = json.loads(_blob(home / "history" / "objects", delivery["normalized_sha256"]))
        groups = {}
        for symbol in delivery["plan"]["symbols"]:
            if symbol in funds:
                raise ValueError("Overlapping ETF captures")
            bars = panels[symbol]["bars"]
            if bars:
                histories[symbol] = bars
            label = ("Marilux paired" if symbol in paired else
                     "GLD sponsor" if symbol == "GLD" and gld_workbook else
                     "Marilux raw inventory" if symbol in staged else None)
            groups.setdefault(label, []).append(symbol)
        for label, symbols in groups.items():
            arguments = {"Marilux paired": dict(reference=marilux_snapshot),
                         "GLD sponsor": dict(gld_workbook=gld_workbook, gld_sha256=gld_sha256),
                         "Marilux raw inventory": dict(inventory=inventory), None: {}}[label]
            report = diagnose_snapshot(home, key, symbols=symbols, start=start, through=through,
                                       all_differences=True, **arguments)
            diagnostics.append(json_bytes(report))
            for symbol in symbols:
                funds[symbol] = _fund(symbol, key, delivery, qualification, report, label, result)
    if funds.keys() != STARTS.keys():
        raise ValueError("Expected all ten ETFs exactly once")
    _block_repeated_series(histories, funds)
    prices = reconcile_bytes(diagnostics, quotes=quotes, additional=additional)
    for symbol, row in funds.items():
        if row["reversals"]:
            points = [p for p in prices["endpoints"] if p["symbol"] == symbol and p["material"]]
            missing = sum(p["tier"] == "missing" for p in points)
            conflicts = sum(p["no_common_match"] for p in points)
            row["blockers"].append(f"Disputed closes above half a cent · {len(points)}. "
                                   f"Without a quote · {missing}. Without a common match to supplied quotes · {conflicts}.")
    events = result["eodhd_qualification"]["independent_events"]["funds"]
    accounting_id = None
    eligible = {s for s, entry in events.items() if "dividends" in entry["evidence"]
                and funds[s]["prices"] == plan["sessions_per_symbol"]}
    for symbol in events.keys() - eligible:
        funds[symbol]["blockers"].append("Accounting unavailable without issuer cash evidence and complete prices")
    if eligible:
        accounting = account(home, pilot[1], issuer, start=start, through=through, symbols=eligible)
        if (accounting["issuer_sha256"] != result["issuer_sha256"]
                or accounting["funds"].keys() != eligible or accounting["snapshot"] != pilot[1]):
            raise ValueError("Accounting evidence changed during replay")
        accounting_id = digest(json_bytes(accounting))
        for symbol, entry in accounting["funds"].items():
            row = funds[symbol]
            row["action_basis"] = entry["action_basis"]
            row["matched_payment_dates"] = entry["matched_payment_dates"]
            row["payment_issues"] = entry["payment_issues"]
            row["payment_timing"] = entry["payment_timing"]
            row["uncovered_split_intervals"] = entry["uncovered_split_intervals"]
            ledger = entry["ledger"]
            if ledger:
                row["drift"] = dict(peak_bp=ledger["peak_adjusted_vs_ex_date_bp"],
                                    peak_date=ledger["peak_adjusted_date"],
                                    terminal_bp=ledger["adjusted_vs_ex_date_bp"],
                                    daily_flags=len(ledger["daily_gaps_over_one_bp"]))
                if ledger["drift_over_one_bp"]:
                    row["blockers"].append("Adjusted price versus issuer ex-date reinvestment drift exceeds 1 bp")
                if ledger["daily_gaps_over_one_bp"]:
                    row["blockers"].append("Daily return differs from issuer ex-date reinvestment by over 1 bp")
            else:
                for reason, day in entry["first_blockers"].items():
                    row["blockers"].append(f"Accounting blocked · {reason.replace('_', ' ')} on {day}")
            if entry["action_basis"] != "ISSUER_COVERED":
                row["blockers"].append("Economic returns lack complete independent action coverage")
            if entry["payment_issues"]:
                dates = sorted(entry["payment_issues"])
                row["blockers"].append(f"Payment timing withheld for {len(dates)} disputed or missing dates. "
                                       f"Check ex-dates {', '.join(dates[:3])}.")
    for row in funds.values():
        row["blockers"] = list(dict.fromkeys(row["blockers"]))
    blocked = (result["status"] != "CHECKED" or any(c["status"] != "PASS" for c in captures.values())
               or any(f["blockers"] for f in funds.values()))
    return dict(schema=1, purpose="historical_audit", research_authorized=False,
                status="BLOCKED" if blocked else "REVIEW", start=str(start), through=str(through),
                expected_sessions=plan["sessions_per_symbol"], pilot_status=result["status"],
                pilot_blockers=result["blockers"], pilot_sha256=digest(json_bytes(result)),
                issuer_sha256=result["issuer_sha256"], marilux_snapshot=marilux_snapshot,
                accounting_sha256=accounting_id, price_evidence_sha256=digest(json_bytes(prices)),
                price_evidence=prices["summary"], price_inputs=prices["inputs"],
                inventory=inventory, gld_sha256=gld_sha256, captures=captures, funds=funds)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    parser.add_argument("--pilot", nargs=2, metavar=("BATCH", "SNAPSHOT"), required=True)
    parser.add_argument("--extra", nargs=2, metavar=("BATCH", "SNAPSHOT"), action="append", required=True)
    parser.add_argument("--marilux-snapshot", required=True)
    parser.add_argument("--issuer", type=Path, required=True)
    parser.add_argument("--inventory")
    parser.add_argument("--quotes", type=Path)
    parser.add_argument("--additional", type=Path)
    parser.add_argument("--gld-workbook", type=Path)
    parser.add_argument("--gld-sha256")
    for option in ("start", "through"):
        parser.add_argument("--" + option, type=date.fromisoformat, required=True)
    report = audit(**vars(parser.parse_args()))
    print(json_bytes(report).decode(), end="")
    if report["status"] == "BLOCKED":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
