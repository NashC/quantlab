"""Reopen blocked ETF adjustments on the exact local checkpoint. Read only."""
import argparse
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path

import duckdb

from quantlab import archive_matrix, explore_eligibility, explore_returns, explore_studio
from quantlab import world_clean_dataset as clean, world_trade_dates
from quantlab.codec import json_bytes
from quantlab.historian import require


FOLLOW_UP = {
    "cash_date": "Check issuer cash per share, ex-date, currency and original closes.",
    "split_date": "Obtain the split notice and verify price and share units.",
    "no_recorded_action": "Check unadjusted and adjusted closes and omitted events.",
    "multiple_event_types": "Review every breach date against prices and event receipts.",
    "mixed_conventions": "Confirm vendor method changes. Do not switch models by day.",
    "cumulative_drift": "Check full-precision adjusted levels and distribution rounding.",
    "share_basis": "Obtain dated evidence of pre- or post-split cash units.",
    "unresolved_terms": "Confirm source terms and action dates before reconstructing.",
}


def diagnose(row, eligibility, terms):
    """Use full diagnostics, including dates hidden by the explorer's five-reason cap."""
    reasons = list(eligibility["blockers"])
    events = {}
    paths = {}
    worst = None
    if terms:
        report, _ = explore_returns.reconstruct(terms)
        reasons.extend(report["blockers"])
        counts = report["convention_counts"]
        paths = report["paths"]
        worst = report["worst_residual"]
        require(not eligibility["blockers"] and len(paths) == 2 and not report["matching_conventions"],
                "Expected a complete conflicting return reconstruction")
        lookup = {t["date"]: t for t in terms[1:]}
        for text in reasons:
            if "unexplained adjusted return gap" in text:
                day = text.split()[0]
                term = lookup[day]
                events[day] = ("cash_date" if Decimal(term["cash"]) else
                               "split_date" if Decimal(term["split"]) != 1 else "no_recorded_action")
        require(len(events) == counts["neither"], "Incomplete daily diagnostics")
        if events:
            kinds = set(events.values())
            batch = next(iter(kinds)) if len(kinds) == 1 else "multiple_event_types"
        elif counts["reinvested"] and counts["backward"]:
            batch = "mixed_conventions"
        else:
            batch = "cumulative_drift"
    else:
        batch = ("share_basis" if any("ambiguous share basis" in reason for reason in reasons)
                 else "unresolved_terms")
    visible = reasons[:5] + ([f"{len(reasons)-5} additional issues"] if len(reasons)>5 else [])
    require(row["state"] == "BLOCKED" and reasons and visible == row["reasons"],
            "Conflict differs from saved qualification")
    return dict(code=row["code"], batch=batch, daily_breaches=events,
                worst_daily=worst, paths=paths, reasons=reasons, next_step=FOLLOW_UP[batch])


def summarize(cases):
    require(len({c["code"] for c in cases}) == len(cases), "Duplicate conflict case")
    by_event = Counter(kind for c in cases for kind in c["daily_breaches"].values())
    dates = Counter(day for case in cases for day in case["daily_breaches"])
    return dict(checked=len(cases), corrections_approved=0, evidence_required=len(cases),
                batches=dict(Counter(case["batch"] for case in cases)),
                daily_breaches=sum(dates.values()), by_event=dict(by_event), shared_breach_dates=sum(n>1 for n in dates.values()),
                common_dates=[dict(day=d, affected=n) for d,n in sorted(dates.items(),key=lambda item:(-item[1],item[0]))[:10] if n>1])


def review(root, matrix, source):
    packet, _ = archive_matrix._load(root/"archive-matrices",matrix)
    require(packet.get("publication") and not packet["research_authorized"] and "database" in source,
            "Expected an exploratory local publication")
    actions = packet["publication"]["actions"]
    blocked = [r for r in packet["instruments"] if r["state"] == "BLOCKED" and r["action_review"]]
    require(len(blocked) == actions["contradictions"] + actions["unresolved_actions"],
            "Action queue differs from publication")
    cases = []
    with archive_matrix._snapshot(source) as snapshot:
        require(archive_matrix._identity(snapshot) == packet["source"], "Different source checkpoint")
        with duckdb.connect(str(snapshot["database"]),read_only=True,config=clean.CONFIG) as db:
            db.begin()
            applied, stale = world_trade_dates.reviewed_histories(db,codes={r["code"] for r in blocked})
            require(not stale, "Stale history review")
            rules = {rule["code"]: rule for rule in applied}
            for row in blocked:
                code = row["code"]
                identity = clean.instrument(db,"US",code)
                require(sum(r["source_rows"] for r in identity["receipts"]) <= clean.MAX_SOURCE_ROWS,
                        "History exceeds limit")
                raw = clean.history(db,identity,rules.get(code),apply_rules=True,version=clean.VERSION)
                history = json.loads(json_bytes(raw))
                result, terms = explore_eligibility.assess(history,packet["days"])
                cases.append(diagnose(row,result,terms))
    return dict(schema=2, matrix=matrix, source=packet["source"], window=packet["window"], research_authorized=False,
                summary=summarize(cases), cases=cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix")
    parser.add_argument("--root", type=Path, default=explore_studio.DEFAULT_ROOT)
    parser.add_argument("--details", action="store_true", help="Print private per-ticker review evidence")
    args = parser.parse_args()
    report = review(args.root,args.matrix,explore_studio.Studio(args.root).source)
    if not args.details:
        del report["cases"]
    print(json.dumps(report,sort_keys=True))
