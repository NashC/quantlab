"""Replay one price snapshot against multiple independent action records without splicing."""
import argparse
import json
import os
from datetime import date
from decimal import Context, Decimal, ROUND_HALF_EVEN, ROUND_HALF_UP, localcontext
from pathlib import Path

from quantlab.action_evidence import audit_evidence
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.data_verification import verify_series
from quantlab.history import _blob, verify
from quantlab.history_coverage import STARTS, _gaps, panel_symbols
from quantlab.history_qualification import qualify
from quantlab.history_sources import normalize, read_sources
from quantlab.records import now
from quantlab.return_reconstruction import reconstruct


def _overlap(primary, secondary, days):
    """Compare as reported. A price mismatch may require investigating share units."""
    def rows(panel):
        return [{key: row[key] for key in ("date", "close", "adjusted_close")}
                for row in panel if days[0] <= row["date"] <= days[-1]]

    left, right = rows(primary), rows(secondary)
    report = verify_series(left, right, sessions=days, fields={"close": "exact", "adjusted_close": "adjusted_return"},
                           all_differences=True)
    levels = report["fields"]["close"]
    common = {row["date"] for row in left} & {row["date"] for row in right}
    shared = [d for d in days if d in common]
    gaps = [dict(date=row["date"], primary=row["candidate"], secondary=row["reference"])
            for row in levels["examples"]]
    raw = dict(expected=len(days), compared=levels["compared"], differences=gaps,
               first=shared[0] if shared else None, last=shared[-1] if shared else None)
    return raw, report["fields"]["adjusted_close"]


def _conflict(kind, item, sources):
    """Describe exact disagreements without inferring a vendor convention or clearing them."""
    values = item["values"]
    if any(value is None for value in values.values()):
        return dict(reason="missing_event")
    if kind == "splits":
        return dict(reason="share_ratio")
    with localcontext(Context(prec=96)):
        amounts = {key: Decimal(value) for key, value in values.items()}
        spread = max(amounts.values()) - min(amounts.values())
        issuer = {v for k, v in amounts.items() if sources[k] == "issuer"}
        feed = {v for k, v in amounts.items() if sources[k] == "EODHD"}
        rules = []
        if len(issuer) == len(feed) == 1:
            original, observed = next(iter(issuer)), next(iter(feed))
            for mode in (ROUND_HALF_EVEN, ROUND_HALF_UP):
                if original.quantize(Decimal("0.00001"), rounding=mode) == observed:
                    rules.append(mode)
        return dict(reason="consistent_with_5dp_rounding" if rules else "cash_amount",
                    spread_usd_per_share=format(spread, "f"), compatible_rounding=rules)


def _action_tasks(symbol, kind, ledger, sources):
    # Contested sessions are already represented by the dated conflict tasks.
    # A complete but contested ledger needs reconciliation, not another download.
    for gap in ledger["uncovered"]:
        yield dict(symbol=symbol, action="verify_interval", ledger=kind, **gap)
    for item in ledger["conflicts"]:
        yield dict(symbol=symbol, action="resolve_conflict", kind=kind, date=item["date"],
                   **_conflict(kind, item, sources))
    for key, source in ledger["sources"].items():
        if source["warnings"]:
            yield dict(symbol=symbol, action="review_record", kind=kind, record=key, warnings=source["warnings"])
    if not any(row["sessions"] == ledger["expected_sessions"] for row in ledger["sources"].values()):
        yield dict(symbol=symbol, action="obtain_complete_record", kind=kind)


def reconcile(home, snapshot, folders, *, start, through, symbols=("SPY", "IEF", "BIL")):
    folders = tuple(folders)
    selected = panel_symbols(symbols)
    manifest = verify(home, snapshot, current=True)
    cutoff = date.fromisoformat(manifest["through"])
    if start < max(STARTS.values()):
        raise ValueError("Batch reconstruction supports the common ten-fund history from May 30, 2007")
    audit = audit_evidence(folders, start=start, through=through, split_through=cutoff,
                           symbols=selected, provider=manifest["provider"])
    panels = json.loads(_blob(home / "history" / "objects", manifest["normalized_sha256"]))
    days = [d.date().isoformat() for d in xnys(start, cutoff).sessions_in_range(start, through)]
    tasks, records, qualified = [], {}, []
    for symbol, actions in sorted(audit["funds"].items()):
        present = {date.fromisoformat(v["date"]) for v in panels.get(symbol, {}).get("bars", [])}
        for gap in _gaps([date.fromisoformat(d) for d in days], present):
            tasks.append(dict(symbol=symbol, action="obtain_paired_prices", **gap))
        for kind, ledger in actions.items():
            tasks.extend(_action_tasks(symbol, kind, ledger, audit["sources"]))
    for folder in folders:
        result = qualify(home, snapshot, evidence=folder, start=start, through=through, symbols=selected)
        key = result["independent_events"]["evidence_sha256"]
        source = result["independent_events"]["source"]
        if key in records or audit["sources"].get(key) != source:
            raise ValueError("Evidence changed during reconciliation")
        prices = {}
        if source == "EODHD":
            files = read_sources(source, folder)
            if digest(files["receipt.json"]) != key:
                raise ValueError("Reference receipt changed during reconciliation")
            prices = normalize(source, files, now())[0]
        funds = {}
        for symbol in selected:
            entry = result["funds"][symbol]
            details = funds[symbol] = dict(blockers=entry["blockers"], status=entry["status"])
            bars = panels.get(symbol, {}).get("bars", [])
            if symbol in prices:
                overlap, returns = _overlap(bars, prices[symbol]["bars"], days)
                details["raw_closes"] = overlap
                details["adjusted_returns"] = returns
                if returns["status"] == "REVIEW":
                    tasks.append(dict(symbol=symbol, action="inspect_provider_adjustments", record=key,
                                      daily=returns["differences"], drift=returns["drift_count"]))
                if overlap["differences"]:
                    tasks.append(dict(symbol=symbol, action="inspect_close_differences", record=key,
                                      count=len(overlap["differences"])))
            checks = audit["funds"][symbol]
            if not any(key in ledger["sources"] for ledger in checks.values()):
                details["reconstruction"] = "NO_ACTION_RECORD"
                continue
            if not bars or bars[0]["date"] > days[0] or bars[-1]["date"] < days[-1]:
                details["reconstruction"] = "INSUFFICIENT_PRICE_WINDOW"
                continue
            path = reconstruct(home, kind="snapshot", key=snapshot, symbol=symbol,
                               evidence=folder, start=start, through=through)
            if path["evidence_sha256"] != key:
                raise ValueError("Evidence changed during reconstruction")
            details["reconstruction"] = {k: path[k] for k in (
                "status", "reconstructed", "compared", "missing_intervals", "first_missing",
                "peak_relative_gap", "daily_gaps_over_one_bp", "source_warnings", "source_flags")}
            if path["daily_gaps_over_one_bp"] or (path["peak_relative_gap"] or {}).get("over_one_bp"):
                tasks.append(dict(symbol=symbol, action="inspect_return_drift", record=key))
        records[key] = dict(source=source, qualification=result["status"], blockers=result["blockers"],
                            qualification_sha256=digest(json_bytes(result)), funds=funds)
        if (key in audit["complete_records"] and result["status"] == "PASS"
                and all(isinstance(v["reconstruction"], dict) and v["reconstruction"]["status"] == "COMPARED"
                        for v in funds.values())):
            qualified.append(key)
    if set(records) != set(audit["sources"]):
        raise ValueError("Evidence set changed during reconciliation")
    for symbol in selected:
        common = set.intersection(*(set(row["funds"][symbol]["blockers"]) for row in records.values()))
        for blocker in sorted(common):
            if "retriev" in blocker.lower() or "timestamp" in blocker.lower():
                tasks.append(dict(symbol=symbol, action="verify_price_receipt", reason=blocker))
    if not qualified:
        tasks.append(dict(action="resolve_single_record_qualification"))
    if verify(home, snapshot, current=True) != manifest:
        raise ValueError("Snapshot changed during reconciliation")
    return dict(schema=2, purpose="historical_evidence_triage", research_authorized=False,
                snapshot=snapshot, coverage=audit, records=records, passing_records=sorted(qualified),
                tasks=sorted(tasks, key=json_bytes), status="BLOCKED" if tasks else "CHECKED")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--home", type=Path, default=Path(os.getenv("QL_HOME", Path.home() / ".quantlab")))
    p.add_argument("--snapshot", required=True)
    p.add_argument("--events", type=Path, action="append", required=True)
    p.add_argument("--start", type=date.fromisoformat, required=True)
    p.add_argument("--through", type=date.fromisoformat, required=True)
    p.add_argument("--symbols", nargs="+", choices=tuple(STARTS), default=["SPY", "IEF", "BIL"])
    args = p.parse_args()
    report = reconcile(args.home, args.snapshot, args.events, start=args.start, through=args.through,
                       symbols=args.symbols)
    print(json_bytes(report).decode(), end="")
    if report["status"] != "CHECKED":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
