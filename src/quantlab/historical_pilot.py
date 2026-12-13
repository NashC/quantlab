"""Check a saved three-ETF EODHD delivery against pinned snapshots and issuer evidence offline."""

import argparse
import os
from datetime import date
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.eodhd_history import process
from quantlab.history_qualification import qualify
from quantlab.price_sensitivity import sensitivity
from quantlab.qualification_review import review

_FUNDS = ("BIL", "IEF", "SPY")


def review_pilot(home, batch, eodhd_snapshot, marilux_snapshot, issuer, *, start, through):
    """Replay the batch without a call budget. Treat EODHD as a comparator only."""
    delivery = process(home, batch)
    if delivery["status"] not in {"COLLECTED", "REVIEW"}:
        raise ValueError("Incomplete EODHD batch. Finish acquisition separately before review")
    plan = delivery["plan"]
    if (tuple(plan["symbols"]) != _FUNDS or plan["first"] != start.isoformat()
            or plan["through"] != through.isoformat()):
        raise ValueError("Expected the BIL, IEF and SPY pilot with the exact requested dates")

    # The same prices can be retrieved twice. Pin the actual receipt and its
    # request chain in addition to the normalized panel.
    secondary = qualify(home, eodhd_snapshot, evidence=issuer, symbols=_FUNDS, start=start, through=through)
    manifest = secondary["current_assessment"]
    receipt = delivery["receipt_sha256"]
    if (manifest["provider"] != "EODHD" or manifest["through"] != plan["through"]
            or manifest["sources"][0]["files"].get("receipt.json") != receipt
            or manifest["normalized_sha256"] != delivery["normalized_sha256"]):
        raise ValueError("EODHD snapshot does not match the verified delivery")
    events = secondary["independent_events"]
    if events["source"] != "issuer":
        raise ValueError("Pilot requires issuer evidence")
    issuer_id = events["evidence_sha256"]
    primary = review(home, marilux_snapshot, (issuer, Path(delivery["delivery"])), start=start, through=through)
    result = primary["batch"]
    if result["coverage"]["sources"] != {issuer_id: "issuer", receipt: "EODHD"}:
        raise ValueError("Issuer or delivery changed during pilot review")

    blockers = []
    if delivery["status"] != "COLLECTED":
        blockers.append("Inspect EODHD receipt warnings and retrieval days")
    if primary["status"] != "CHECKED":
        blockers.append("Resolve the Marilux qualification tasks")
    if issuer_id not in result["passing_records"]:
        blockers.append("Issuer record did not independently support the complete Marilux window")
    if events["status"] != "PASS":
        blockers.append("Reconcile EODHD prices and actions against the issuer record")

    # Unconverted post-split volume prevents approval as a primary source.
    # Any other blocker also needs review before relying on the comparison.
    volume_only = "As-traded volume conversion requires independent reconciliation"
    if manifest["issues"] or any(set(f["blockers"]) - {volume_only} for f in secondary["funds"].values()):
        blockers.append("Inspect EODHD qualification findings beyond volume basis")

    prices = sensitivity(home, eodhd_snapshot, marilux_snapshot, start=start, through=through)
    # The cross-provider comparison expects incomparable volume units.
    # Never let that exception hide another unverified field or weak receipt.
    if prices["comparison_status"] in {"INCOMPLETE", "REVIEW"}:
        blockers.append("Inspect the full OHLC and adjusted price comparison")
    for symbol, item in prices["funds"].items():
        for name, field in item["fields"].items():
            if field["status"] == "UNVERIFIED" and (name != "volume" or field["mode"] != "diagnostic"):
                blockers.append(f"{symbol} has unverified {name}")
        if item["possible_reimport"]:
            blockers.append(f"{symbol} may be a reimport of the same prices")
    # A worst-case bound is not an observed error or an approval rule.
    notes = ["Inspect portfolio sensitivity bounds above one basis point"] if prices["joint_bounds_over_one_bp"] else []
    overlap = {}
    for symbol, fund in result["records"][receipt]["funds"].items():
        raw, adjusted = fund["raw_closes"], fund["adjusted_returns"]
        overlap[symbol] = dict(closes=raw["compared"], returns=adjusted["compared"],
                               close_differences=len(raw["differences"]), daily_flags=adjusted["differences"],
                               drift_flags=adjusted["drift_count"])
        if (raw["compared"] != plan["sessions_per_symbol"]
                or adjusted["compared"] != plan["sessions_per_symbol"] - 1):
            blockers.append(f"{symbol} lacks exact paired price coverage")
    return dict(schema=2, purpose="historical_pilot_comparison", research_authorized=False,
                status="BLOCKED" if blockers else "CHECKED", blockers=blockers, review_notes=notes,
                eodhd_snapshot=eodhd_snapshot, marilux_snapshot=marilux_snapshot, issuer_sha256=issuer_id,
                delivery={k: delivery[k] for k in ("status", "plan", "receipt_sha256", "normalized_sha256",
                                                   "warnings", "retrieval_days")},
                overlap=overlap, price_sensitivity=prices, marilux_review=primary,
                eodhd_qualification_sha256=digest(json_bytes(secondary)),
                eodhd_qualification=dict(status=secondary["status"], blockers=secondary["blockers"],
                                         funds=secondary["funds"], independent_events=events))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    parser.add_argument("--batch", required=True)
    parser.add_argument("--eodhd-snapshot", required=True)
    parser.add_argument("--marilux-snapshot", required=True)
    parser.add_argument("--issuer", type=Path, required=True)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--through", type=date.fromisoformat, required=True)
    result = review_pilot(**vars(parser.parse_args()))
    print(json_bytes(result).decode(), end="")
    if result["status"] != "CHECKED":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
