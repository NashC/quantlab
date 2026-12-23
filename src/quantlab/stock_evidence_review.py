"""Join a pinned US common stock cohort to action and lifecycle evidence, without scoring."""
import argparse
from collections import Counter
import json
from pathlib import Path

import duckdb

from quantlab import archive_matrix, explore_inputs, rotation_dates, world_clean_dataset as clean
from quantlab import world_trade_dates as dates, world_quality
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.records import record


def cohort(report):
    require(report["schema"] == 2 and report["state"] == "SCREEN_ONLY"
            and report["research_authorized"] is report["eligible_for_backtest"] is False
            and report["listings"] == len(report["rows"]), "Expected a complete venue screen")
    days = rotation_dates.sessions(report["window"])
    require(days == report["calendars"]["XNYS"], "Inconsistent stock calendar")
    rows = [r for r in report["rows"] if r["market"]=="US" and r["asset_class"]=="Common Stock"]
    require(Counter(r["gate"] for r in rows) == report["totals"]["US/Common Stock"],
            "Stock inventory totals differ")
    candidates = [r for r in rows if r["gate"]=="needs_action_and_lifecycle_review"]
    require(candidates and len({r["code"] for r in candidates})==len(candidates)
            and all(isinstance(r["isin"],str) and r["isin"].strip() and
                    (r["venue"] or "").strip().upper() in world_quality.VENUES for r in candidates)
            and len({r["isin"].strip().upper() for r in candidates})==len(candidates)
            and all(r["calendar"]=="XNYS" and r["observations"]==len(days)
                    and not any(r[k] for k in ("missing","duplicate_or_extra","invalid_or_extra",
                                               "review_receipts","source_block"))
                    and r["receipts"]==[1,1,1] and r["quote_unit"]=="USD"
                    and r["population"] in ("active","delisted") for r in candidates),
            "Invalid stock candidates")
    return days,{r["code"]:r for r in candidates}


def lifecycle(db, candidates, days):
    codes = sorted(candidates)
    directory = db.execute("""
        SELECT code,isin,population,venue,currency,asset_class,addressable
        FROM (SELECT *, count(*) OVER (PARTITION BY upper(trim(isin))) AS uses
              FROM listings WHERE market='US') WHERE uses=1 AND code IN (SELECT unnest(?))
    """,[codes]).fetchall()
    require(sorted(t[0] for t in directory)==codes, "Ambiguous stock identity")
    for code,isin,pop,venue,unit,asset,valid in directory:
        r = candidates[code]
        require(valid and asset=="Common Stock" and
                (isin,pop,venue,unit)==(r["isin"],r["population"],r["venue"],r["quote_unit"]),
                "Stock listing changed")
    # Post-window bars are review evidence only. They must never enter a ranking.
    tails = dict(db.execute("""
        SELECT code,max(session)::VARCHAR FROM prices JOIN receipts USING(id)
        WHERE market='US' AND kind='eod' AND code IN (SELECT unnest(?))
        AND session>=? AND close_price>0 AND volume>0 GROUP BY code
    """,[codes,days[-1]]).fetchall())
    require(tails.keys()==candidates.keys(), "Missing terminal observations")
    payments = {code:Counter() for code in codes}
    for code,status,count in db.execute("""
        WITH events AS (
          SELECT code,ex_date,try_cast(payable AS DATE) AS paid
          FROM distributions JOIN receipts USING(id)
          WHERE market='US' AND kind='div' AND code IN (SELECT unnest(?))
                AND ex_date>? AND ex_date<=?
        )
        SELECT code,CASE WHEN paid IS NULL THEN 'undated' WHEN paid<ex_date THEN 'before_ex'
                    WHEN paid>? THEN 'after_window' WHEN paid>ex_date THEN 'deferred'
                    ELSE 'same_day' END AS status,count(*) FROM events GROUP BY ALL
    """,[codes,days[0],days[-1],days[-1]]).fetchall():
        payments[code][status] = count
    return {c:dict(population=candidates[c]["population"],isin=candidates[c]["isin"],
                   venue=candidates[c]["venue"],last_positive_observation=tails[c],
                   observed_after_window=tails[c]>days[-1],payments=dict(payments[c]),
                   payment_review=bool(payments[c]["undated"] or payments[c]["before_ex"]),
                   exit_review=candidates[c]["population"]=="delisted" or tails[c]==days[-1])
            for c in codes}


def combine(details, actions):
    require(details.keys()==actions.keys() and all(type(a["reconciled"]) is bool
            for a in actions.values()), "Stock checks do not cover the same cohort")
    queue = Counter()
    probe = Counter()
    unavailable = Counter()
    rows = {}
    for code,detail in sorted(details.items()):
        action = actions[code]
        if "action_counts" in action:
            require(action["action_counts"]["distributions"] == sum(detail["payments"].values()),
                    "Payment and distribution counts differ")
        needs = ["dated_identity","historical_membership"]
        if detail["exit_review"]:
            needs.append("exit_timing_and_proceeds")
        if detail["payment_review"]:
            needs.append("payment_dates")
        if not action["reconciled"]:
            needs.append("action_reconciliation")
        if action.get("empty_endpoints"):
            needs.append("empty_action_evidence")
        queue.update(needs)
        comparison = action.get("closure_probe")
        if comparison is None:
            probe["unavailable"] += 1
            unavailable[action.get("closure_exclusion","not_evaluated")] += 1
        elif action["reconciled"]:
            probe["both" if comparison["passes"] else "original_only"] += 1
        else:
            probe["closure_only" if comparison["passes"] else "neither"] += 1
        rows[code] = dict(**detail,actions=action,needs=needs)
    return dict(state="EVIDENCE_REVIEW", eligible_for_backtest=False, research_authorized=False,
                rows=rows,summary=dict(stocks=len(rows), needs=dict(queue), closure_probe=dict(probe),
                   closure_exclusions=dict(unavailable),
                   identity_and_membership_only=sum(len(row["needs"])==2 for row in rows.values()),
                   reconciled=sum(a["reconciled"] for a in actions.values()),
                   populations=dict(Counter(d["population"] for d in details.values())),
                   later_observations=sum(d["observed_after_window"] for d in details.values()),
                   payments=dict(sum((Counter(d["payments"]) for d in details.values()),Counter()))))


def review(path, expected, source):
    from quantlab import stock_action_screen
    raw = explore_inputs._read(path,128<<20)
    require(digest(raw)==expected, "Different venue report")
    report = json.loads(raw)
    days, candidates = cohort(report)
    with archive_matrix._snapshot(source) as view:
        require(archive_matrix._identity(view)==report["source"], "Different stock archive")
        with duckdb.connect(str(view["database"]),read_only=True,config=clean.CONFIG) as db:
            db.begin()
            details = lifecycle(db,candidates,days)
            actions = stock_action_screen.screen(db,days,sorted(candidates))
        require(archive_matrix._identity(view)==report["source"], "Stock archive changed")
    return dict(schema=1,venue_sha256=expected,source=report["source"],window=report["window"],
                **combine(details,actions))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("venues",type=Path)
    parser.add_argument("sha256")
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    data = review(args.venues,args.sha256,dict(database=dates.DEFAULT_DATABASE,quality=dates.DEFAULT_QUALITY))
    if args.out:
        record(explore_inputs.private_output(args.out),data)
    print(json.dumps(dict(sha256=digest(json_bytes(data)),state=data["state"],**data["summary"]),sort_keys=True))
