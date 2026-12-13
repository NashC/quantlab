"""Check a paired Marilux retrieval against a fixed EODHD pilot without moving the study dates."""

import argparse
import json
import os
from datetime import date
from pathlib import Path

from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.historical_pilot import review_pilot
from quantlab.history import _blob, verify
from quantlab.history_coverage import STARTS, _calendar, panel_coverage
from quantlab.history_sources import _label

_FUNDS = ("BIL", "IEF", "SPY")


def _receipts(objects, manifest):
    """verify() already replayed each prepared bundle, both hashes and the acquisition time bounds."""
    receipts = {}
    for source in manifest["sources"]:
        files = source["files"]
        key = files.get("acquisition.json")
        if not key:
            continue  # A bundle-level timestamp alone cannot date two individual exports.
        receipt = json.loads(_blob(objects, key))
        pair, = [p for p in receipt["pairs"] if p["raw"] in files and p["adj"] in files]
        groups = [s for group in receipt["pairs"] for s in group["symbols"]]
        names = [group[mode] for group in receipt["pairs"] for mode in ("raw", "adj")]
        if (receipt["source_url"] != "https://marilux.dev/en/data"
                or sorted(groups) != sorted(receipt["symbols"]) or len(set(groups)) != len(groups)
                or set(groups) != receipt["coverage"].keys()
                or set(names) != receipt["files"].keys() or len(set(names)) != len(names)
                or pair["symbols"] != source["symbols"]):
            raise ValueError("Reviewed pair does not match imported symbols")
        for mode in ("raw", "adj"):
            label = _label(pair[mode], mode)
            if (not label or not pair[mode].endswith(".zip") or label[2].isoformat() != pair["start"]
                    or label[3].isoformat() != manifest["through"]):
                raise ValueError("Original ZIP dates differ from the reviewed retrieval")
        for symbol in source["symbols"]:
            span = manifest["funds"][symbol]["coverage"]
            reported = dict(first=span["observed_first"], last=span["observed_last"], paired=span["rows"],
                            missing_since_fund_start=span["missing_sessions"])
            cutoff = date.fromisoformat(manifest["through"])
            first = max(STARTS[symbol], date.fromisoformat(pair["start"]))
            sessions = _calendar(cutoff).sessions_in_range(first, cutoff)
            if (span["unexpected_rows"] or receipt["coverage"].get(symbol) != reported
                    or sessions.empty or reported["paired"] != len(sessions)
                    or reported["first"] != sessions[0].date().isoformat() or reported["last"] != manifest["through"]):
                raise ValueError(f"{symbol} acquisition coverage differs from paired sessions")
            receipts[symbol] = dict(
                acquisition_sha256=key, time_source=receipt["time_source"],
                raw_utc=receipt["files"][pair["raw"]]["retrieved_at_utc"],
                adjusted_utc=receipt["files"][pair["adj"]]["retrieved_at_utc"],
            )
    return receipts


def refresh(home, batch, eodhd_snapshot, marilux_snapshot, issuer, *, start, through, capture_through):
    """Diagnose stale deliveries and missing timestamps while preserving every pilot finding."""
    if not start < through <= capture_through or not xnys(start, capture_through).is_session(capture_through):
        raise ValueError("Use a capture session on or after the final study close")
    pilot = review_pilot(home, batch, eodhd_snapshot, marilux_snapshot, issuer, start=start, through=through)
    manifest = verify(home, marilux_snapshot, current=True)
    objects = home / "history" / "objects"
    receipts = _receipts(objects, manifest)
    panels = json.loads(_blob(objects, manifest["normalized_sha256"]))
    expected = capture_through.isoformat()
    dates = {s: [date.fromisoformat(row["date"]) for row in panels.get(s, {}).get("bars", [])]
             for s in _FUNDS}
    capture = panel_coverage(dates, symbols=_FUNDS, start=start, through=capture_through)
    evidence = pilot["marilux_review"]["batch"]["coverage"]
    blockers = list(pilot["blockers"])
    if manifest["through"] != expected:
        blockers.append(f"Expected Marilux cutoff {expected}, received {manifest['through']}")
    funds = {}
    for symbol, overlap in sorted(pilot["overlap"].items()):
        gaps = capture["gaps_by_symbol"][symbol]
        receipt = receipts.get(symbol)
        if not receipt:
            blockers.append(f"{symbol} needs reviewed retrieval times for both original ZIPs")
        if gaps:
            blockers.append(f"{symbol} lacks paired prices from {gaps[0]['first']} through {gaps[0]['last']}")
        # A later capture can change historical volume units. Keep the issuer split
        # horizon distinct from the shorter cash and price comparison window.
        actions = evidence["funds"][symbol]
        issuer_complete = {kind: pilot["issuer_sha256"] in report["complete_records"]
                           for kind, report in actions.items()}
        funds[symbol] = dict(
            overlap, timestamped=bool(receipt), receipt=receipt,
            capture_complete=manifest["through"] == expected and not gaps,
            missing_sessions=sum(gap["sessions"] for gap in gaps), gaps=gaps,
            issuer_complete=issuer_complete,
        )
    return dict(
        schema=1, purpose="pilot_refresh", research_authorized=False,
        status="BLOCKED" if blockers else "CHECKED", blockers=blockers,
        start=start.isoformat(), through=through.isoformat(), capture_through=expected,
        observed_through=manifest["through"], expected_sessions=pilot["delivery"]["plan"]["sessions_per_symbol"],
        capture_sessions=capture["expected_sessions"], pilot_sha256=digest(json_bytes(pilot)),
        marilux_snapshot=marilux_snapshot, eodhd_snapshot=eodhd_snapshot,
        issuer_sha256=pilot["issuer_sha256"], funds=funds, review_notes=pilot["review_notes"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QL_HOME", Path.home() / ".quantlab")))
    parser.add_argument("--batch", required=True)
    parser.add_argument("--eodhd-snapshot", required=True)
    parser.add_argument("--marilux-snapshot", required=True)
    parser.add_argument("--issuer", type=Path, required=True)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--through", type=date.fromisoformat, required=True)
    parser.add_argument("--capture-through", type=date.fromisoformat, required=True)
    result = refresh(**vars(parser.parse_args()))
    print(json_bytes(result).decode(), end="")
    if result["status"] != "CHECKED":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
