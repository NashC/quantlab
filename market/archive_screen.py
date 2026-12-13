"""Screen one complete delivery per ETF for use as a retrospective reference."""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from historian import HOME, read, require
from verify_historian import check


def _revisions(db):
    results = defaultdict(list)
    for ticker, other, overlap, raw, adjusted, first in db.execute("""
        SELECT s.ticker,p.snapshot,count(*),countif(s.close_price<>p.close_price),
               countif(s.adjusted_close<>p.adjusted_close),
               min(s.session) FILTER (s.close_price<>p.close_price OR s.adjusted_close<>p.adjusted_close)
        FROM selected_prices s JOIN prices p USING(ticker,session)
        WHERE s.snapshot<>p.snapshot GROUP BY 1,2 ORDER BY 1,2""").fetchall():
        results[ticker].append(dict(other=other, overlap=overlap, raw_changes=raw,
                                    adjusted_changes=adjusted, first_difference=first.isoformat() if first else None))
    return results


def _assessment(manifest, symbol, revisions, calendar):
    fund = manifest["funds"][symbol]
    evidence, coverage = fund["evidence"], fund["coverage"]
    blockers, warnings, missing = [], [], []
    if manifest["schema"] != 2:
        blockers.append("Sector and industry histories are limited to archive diagnostics")
    if evidence["receipt_review"]:
        blockers.append("Resolve the unattributed receipt review")
    if evidence["flagged_responses"]:
        blockers.append("Review flagged responses " + ", ".join(evidence["flagged_responses"]))
    if fund["actions"] != "EODHD reported" or evidence.get("gaps"):
        blockers.append("Obtain complete provider dividend and split coverage")
    if coverage["status"] != "PASS":
        blockers.append(f"Reconcile {coverage['missing_sessions']} missing, "
                        f"{coverage['unexpected_rows']} unexpected and {coverage['duplicate_rows']} duplicate sessions")
    if evidence.get("excluded_zero_volume"):
        blockers.append(f"Review {len(evidence['excluded_zero_volume'])} excluded zero-volume quotes")
    # Expand only verified gaps. Never guess dates from weekdays or fill a price.
    for gap in coverage["gaps"]:
        days = sorted(day for day in calendar if gap["first"] <= day <= gap["last"])
        if gap["sessions"] == 1 and gap["first"] == gap["last"]:
            days = [gap["first"]]
        if days and len(days) == gap["sessions"] and days[0] == gap["first"] and days[-1] == gap["last"]:
            missing.extend(days)
        else:
            warnings.append(f"See unexpanded gap {gap['first']} to {gap['last']}")
    flags = fund["validation"]["flags"]
    explained = [f for f in flags if f["reason"] == "return_gap" and
                 fund["cash_diagnostics"].get(f["date"]) == "consistent_with_backward_adjustment"]
    if explained:
        warnings.append(f"{len(explained)} return flags fit backward discounting. Independent evidence still required")
    for reason, count in sorted(Counter(f["reason"] for f in flags if f not in explained).items()):
        blockers.append(f"Investigate {count} {reason.replace('_', ' ')} flags")
    if any(item["raw_changes"] for item in revisions):
        blockers.append("Investigate raw close revisions across deliveries")
    if any(item["adjusted_changes"] for item in revisions):
        warnings.append("Adjusted closes differ across deliveries. Compare adjustment anchors")
    if fund["status"] != "PASS" and not blockers:
        blockers.append("Resolve provider validation review")
    if manifest["issues"] and not evidence["receipt_review"] and not evidence["flagged_responses"]:
        warnings.extend(manifest["issues"])
    return dict(status="BLOCKED" if blockers else "REFERENCE_CANDIDATE", research_authorized=False,
                blockers=blockers, warnings=warnings, missing_dates=missing, gap_ranges=coverage["gaps"],
                flags=flags, discount_consistent_dates=[f["date"] for f in explained], comparisons=revisions)


def screen(db, history):
    audit = check(db, history)
    revisions = _revisions(db)
    # Sessions from hash-verified complete XNYS deliveries can locate the interior
    # of a gap in another fund. The research engine replays its own XNYS calendar.
    calendar = {d.isoformat() for d, in db.execute("""
        SELECT DISTINCT session FROM selected_prices p JOIN captures c USING(ticker,snapshot)
        WHERE json_extract_string(c.quality_json, '$.coverage.status')='PASS'""").fetchall()}
    funds = {}
    for ticker, key, first, last, bars in db.execute("""
            SELECT ticker,snapshot,first_session,last_session,bars FROM longest_capture ORDER BY ticker""").fetchall():
        manifest = read(history / "snapshots", key)
        item = _assessment(manifest, ticker.removesuffix(".US"), revisions[ticker], calendar)
        funds[ticker] = dict(item, snapshot=key, first=first.isoformat(), through=last.isoformat(), bars=bars)
    require(len(funds) == db.execute("SELECT count(DISTINCT ticker) FROM captures").fetchone()[0],
            "Missing selected ETF")
    return dict(schema=1, purpose="historian_reference_screen", research_authorized=False,
                pending=["Select a study window and paired primary", "Verify independent actions and sensitivity",
                         "Obtain owner approval and registration"],
                counts=dict(Counter(x["status"] for x in funds.values())), funds=funds, audit=audit)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--history", type=Path, default=HOME / "history")
    args = parser.parse_args()
    with duckdb.connect(str(args.database), read_only=True, config={"enable_external_access": False}) as db:
        print(json.dumps(screen(db, args.history), sort_keys=True, indent=2))
