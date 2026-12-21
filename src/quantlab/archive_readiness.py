"""P59 · Inventory every retained US ETF screen outcome before portfolio selection."""

from collections import Counter
from datetime import date
import json
from pathlib import Path

from quantlab import coverage_delta, explore
from quantlab.codec import digest, json_bytes
from quantlab.explore_inputs import private_output
from quantlab.historian import require
from quantlab.records import record


def arguments(actions):
    parser = actions.add_parser("archive-readiness", help="Inventory one private P55 ETF coverage snapshot")
    parser.add_argument("--snapshot", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--query", default="", help="Filter by ticker substring or exact status, outcome or exclusion reason")


def _outcome(row):
    if row["status"] in ("PARTIAL", "UNTOUCHED"):
        return "unknown"
    if row["status"] == "BLOCK":
        return "blocked"
    if row["status"] == "REVIEW":
        return "review"
    return "candidate" if row["covered"] else "excluded"


def inventory(snapshot, query=""):
    """Filter detail only. Counts always cover the entire verified snapshot."""
    end = date(2025, 12, 31)
    calendars = {y: explore.sessions_for(date(end.year-y, 12, 31), end) for y in coverage_delta.YEARS}
    try:
        report, rows, cohorts = coverage_delta._load(snapshot, calendars)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid ETF coverage snapshot") from exc
    require(isinstance(query, str) and len(query) <= 128, "Invalid inventory query")
    term = query.strip().casefold()
    details, horizons = [], {}
    counts = {y: Counter() for y in calendars}
    for code in sorted(rows[1]):
        status = rows[1][code]["status"]
        words = [status]
        windows = {}
        for y in calendars:
            row = rows[y][code]
            outcome = _outcome(row)
            counts[y][outcome] += 1
            reasons = row["excluded"]
            words.extend([outcome, *reasons])
            windows[str(y)] = dict(outcome=outcome, price_covered=row["covered"], excluded=reasons,
                                   preview_covered=row["preview_covered"], preview_excluded=row["preview_excluded"],
                                   zero_bars_removed=row["removed"])
        if term in code.casefold() or any(term == word.casefold() for word in words):
            details.append(dict(code=code, status=status, windows=windows))
    for y, days in calendars.items():
        tally = counts[y]
        require(sum(tally.values()) == report["funds"] and tally["candidate"] == len(cohorts[y]["screened_covered"]),
                "Inventory totals disagree with coverage")
        horizons[str(y)] = dict(opening=days[0], through=days[-1], sessions=len(days),
                                price_covered=len(cohorts[y]["price_covered"]),
                                outcomes={k: tally[k] for k in ("candidate", "excluded", "review", "blocked", "unknown")})
    # The retained envelope hashes the ordered index. Bind this view to the
    # verified content independently of input row order and gzip encoding.
    source = dict(report=report, index=[rows[y][k] for y in calendars for k in sorted(rows[y])])
    return dict(schema=1, scope="us_etf_coverage", checkpoint=report["checkpoint"],
                normalized_source_sha256=digest(json_bytes(source)), population=report["funds"],
                horizons=horizons, query=term, matched=len(details), listings=details,
                qualification="not_checked", research_authorized=False,
                next_step="Run panel-check on the pinned holdings, dates and warm-up before scoring.")


def run(args):
    result = inventory(args.snapshot, args.query)
    record(private_output(args.out), result)
    print(json.dumps(dict(sha256=digest(json_bytes(result)),
                          **{k: v for k, v in result.items() if k != "listings"}), indent=2))
