"""Group verified price and action findings for review without modifying source data."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import duckdb

from quantlab import world_duplicate_blocks, world_quality, world_trade_dates
from quantlab.historian import require
from quantlab.records import record


VERSION = 1
EXAMPLES = 3
DUPLICATE_EXAMPLES = 10
DUPLICATE_BLOCK_EXAMPLES = 3
CONFIG = {"threads": 2, "memory_limit": "1GB", "preserve_insertion_order": False,
          "max_temp_directory_size": "0MB"}
NEXT_CHECK = {
    "impossible_trading_date": "Check the exact listing dates and the venue calendar before proposing an exclusion.",
    "price_date_anomaly": "Check the provider row before changing a malformed, repeated or out-of-order date.",
    "unverified_trading_boundary": "Obtain dated listing or halt evidence. Zero volume alone is inconclusive.",
    "missing_session": "Check for a closure, halt or missing bar in a dated venue record.",
    "corporate_action_mismatch": "Check the issuer's event date, currency and share units against the recorded price path.",
    "repeated_price_history": "Check listing identity and stored raw evidence before treating shared price blocks as contamination.",
}

# Every observation points at an endpoint and, where available, the original row.
FINDING_EVENTS = """
    SELECT f.market,f.code,
           CASE WHEN f.kind='eod' AND f.reason IN ('invalid_date','duplicate_date','date_order')
                THEN 'price_date_anomaly' ELSE 'corporate_action_mismatch' END AS category,
           f.reason,f.severity,f.kind,r.id,NULL::INTEGER,NULL::DATE,f.occurrences,f.detail
    FROM findings f JOIN addresses a USING(market,code)
    LEFT JOIN receipts r ON f.market=r.market AND f.code=r.code AND f.kind=r.kind
    WHERE (f.kind='eod' AND f.reason IN ('invalid_date','duplicate_date','date_order'))
       OR f.reason IN ('action_adjustment_gap','unexplained_adjustment','currency_mismatch',
                       'nonpositive_ex_basis','simultaneous_actions','invalid_cash','invalid_split')
"""

DATE_EVENTS = """
    SELECT g.market,g.code,'missing_session','missing_expected_session','REVIEW','eod',
           g.id,g.ordinal,g.first_missing_session,g.missing_sessions,NULL
    FROM gaps g
    UNION ALL
    SELECT e.market,e.code,'corporate_action_mismatch',e.timing,'REVIEW',e.kind,
           e.id,e.ordinal,e.ex_date,1,NULL
    FROM unmatched_actions e
    UNION ALL
    SELECT a.market,a.code,'impossible_trading_date','outside_mapped_calendar','REVIEW','eod',
           p.id,p.ordinal,p.session,1,NULL
    FROM calendar_bars b JOIN prices p USING(id) JOIN calendar_scope a USING(id)
    ANTI JOIN sessions s USING(session)
    WHERE b.outside>0
"""

GROUPS = """
    WITH arrivals AS (
        SELECT market,code,max(id) AS last_receipt
        FROM receipts WHERE code IS NOT NULL GROUP BY ALL
    )
    SELECT * FROM (
    SELECT e.category,e.reason,e.severity,e.endpoint,e.market,a.venue,
           count(DISTINCT e.code) AS affected_histories,sum(e.occurrences)::BIGINT AS occurrences,
           count(DISTINCT e.code) FILTER (WHERE r.last_receipt>?) AS histories_touched_since_baseline,
           count(DISTINCT e.code) FILTER (WHERE e.receipt>?) AS histories_with_new_evidence,
           coalesce(sum(e.occurrences) FILTER (WHERE e.receipt>?),0)::BIGINT AS occurrences_on_new_receipts
    FROM review_events e JOIN addresses a USING(market,code) JOIN arrivals r USING(market,code)
    GROUP BY ALL
    )
    ORDER BY CASE severity WHEN 'BLOCK' THEN 0 WHEN 'REVIEW' THEN 1 ELSE 2 END,
             histories_with_new_evidence DESC,histories_touched_since_baseline DESC,affected_histories DESC,
             category,reason,market,venue,endpoint,severity
"""

SAMPLES = """
    WITH examples AS (
        SELECT e.category,e.reason,e.severity,e.endpoint,e.market,a.venue,
               e.code,e.receipt,r.sha256,e.ordinal,e.session,e.occurrences,e.detail,
               coalesce(e.receipt>?,false) AS evidence_is_new
        FROM review_events e JOIN addresses a USING(market,code) LEFT JOIN receipts r ON e.receipt=r.id
        QUALIFY row_number() OVER (
            PARTITION BY e.category,e.reason,e.severity,e.endpoint,e.market,a.venue,e.code
            ORDER BY evidence_is_new DESC,e.occurrences DESC,e.session,e.receipt,e.ordinal,e.detail
        )=1
    )
    SELECT * FROM examples
    QUALIFY row_number() OVER (
        PARTITION BY category,reason,severity,endpoint,market,venue
        ORDER BY evidence_is_new DESC,occurrences DESC,code,session,receipt,ordinal,detail
    )<=?
    ORDER BY category,reason,severity,endpoint,market,venue,
             evidence_is_new DESC,occurrences DESC,code,session,receipt,ordinal,detail
"""
GROUP_KEY = ("category", "reason", "severity", "endpoint", "market", "venue")


def check_baseline(db, baseline, checkpoint):
    if baseline is None:
        return 0
    earlier = baseline["checkpoint"]
    first = earlier["responses"]
    require(baseline.get("projection_verified") is True and baseline.get("report_version") == world_quality.VERSION
            and type(first) is int and 0 <= first <= checkpoint["responses"]
            and all(earlier[key] == checkpoint[key] for key in ("vintage", "schema", "screen_version"))
            and (first != checkpoint["responses"] or earlier == checkpoint),
            "Use an earlier verified quality snapshot from this vintage")
    lineage, _ = world_quality.receipt_lineage(db, through=first)
    require(lineage == earlier["receipt_lineage_sha256"], "Review queue baseline has different receipt history")
    return first


def date_preview_events(db):
    histories, skipped = world_trade_dates.reviewed_histories(db)
    candidates = world_trade_dates.boundary_candidates(db, histories)
    reviewed = [(history["market"], history["code"], "impossible_trading_date", price["reason"], "REVIEW", "eod",
                 price["receipt"], price["ordinal"], price["session"], 1, "Reviewed trading-date exclusion")
                for history in histories for price in history["excluded_prices"]]
    unverified = [
        ("US", entry["code"], "unverified_trading_boundary", reason, "REVIEW", "eod",
         entry["receipt"], None, date_mark, entry[count], "Unresolved zero-volume boundary rows")
        for entry in candidates
        for reason, date_mark, count in (
            ("leading_zero_volume_boundary", entry["first_bar"], "unresolved_leading_rows"),
            ("trailing_zero_volume_boundary", entry["last_bar"], "unresolved_trailing_rows"),
        ) if entry[count] > 0
    ]
    if events := reviewed + unverified:
        db.executemany("INSERT INTO review_events VALUES (?,?,?,?,?,?,?,?,?,?,?)", events)
    return dict(reviewed_price_exclusions=len(reviewed), skipped_rules=skipped)


def review_groups(db, since):
    examples = {}
    for sample in world_quality.rows(db, SAMPLES, [since, EXAMPLES]):
        key = tuple(sample.pop(field) for field in GROUP_KEY)
        examples.setdefault(key, []).append(sample)
    groups = world_quality.rows(db, GROUPS, [since, since, since])
    for group in groups:
        key = tuple(group[field] for field in GROUP_KEY)
        group.update(examples=examples[key], next_check=NEXT_CHECK[group["category"]])
    return groups


def repeated_cohorts(groups, since):
    """Join the exact same histories across matching quarterly blocks."""
    blocks_by_cohort = defaultdict(list)
    for group in groups:
        members = tuple(sorted((item["market"], item["code"], item["receipt"]) for item in group["members"]))
        blocks_by_cohort[members].append(group)

    ordered = sorted(blocks_by_cohort.items(), key=lambda item: (
        -sum(receipt > since for _, _, receipt in item[0]), -len(item[0]), -len(item[1]), item[0],
    ))
    samples = []
    for members, blocks in ordered[:DUPLICATE_EXAMPLES]:
        by_quarter = sorted(blocks, key=lambda block: (block["quarter"], block["signature"]))
        by_evidence = sorted(members, key=lambda member: (member[2] <= since, member))
        samples.append(dict(
            histories=len(members),
            histories_with_new_receipts=sum(receipt > since for _, _, receipt in members),
            matching_blocks=len(blocks),
            matched_observations=sum(block["observations"] * len(members) for block in blocks),
            first_matched_session=min(block["first_session"] for block in blocks),
            last_matched_session=max(block["last_session"] for block in blocks),
            examples=[dict(market=market, code=code, receipt=receipt)
                      for market, code, receipt in by_evidence[:EXAMPLES]],
            block_examples=[dict(quarter=block["quarter"], signature=block["signature"])
                            for block in by_quarter[:DUPLICATE_BLOCK_EXAMPLES]],
        ))
    return dict(count=len(ordered),
                with_new_receipts=sum(any(receipt > since for _, _, receipt in cohort) for cohort, _ in ordered),
                examples=samples)


def duplicate_summary(report, since):
    groups = report["groups"]

    def new_members(group):
        return sum(member["receipt"] > since for member in group["members"])

    ordered = sorted(groups, key=lambda group: (
        -new_members(group), -len(group["members"]), -group["observations"],
        group["first_session"], group["signature"],
    ))
    examples = []
    for group in ordered[:DUPLICATE_EXAMPLES]:
        members = sorted(group["members"], key=lambda member: (
            member["receipt"] <= since, member["market"], member["code"], member["receipt"],
        ))
        examples.append(dict(signature=group["signature"], quarter=group["quarter"],
                             first_session=group["first_session"],
                             last_session=group["last_session"], observations=group["observations"],
                             members=len(members), members_on_new_receipts=new_members(group),
                             examples=members[:EXAMPLES]))
    return dict(**report["counts"], groups_with_new_receipts=sum(new_members(group) > 0 for group in groups),
                first_year=report["first_year"], last_year=report["last_year"], examples=examples,
                cohorts=repeated_cohorts(groups, since),
                next_check=NEXT_CHECK["repeated_price_history"])


def build(db, quality, first_year, last_year, *, baseline=None, market=None):
    """Build all review categories from one read-only, checkpoint-pinned transaction."""
    duplicate_report = world_duplicate_blocks.scan(db, quality, first_year, last_year, market)
    checkpoint = duplicate_report["checkpoint"]
    since = check_baseline(db, baseline, checkpoint)
    db.execute(world_quality.DIRECTORY)
    if market is not None:
        (known_market,) = db.execute("SELECT EXISTS (SELECT 1 FROM addresses WHERE market=?)", [market]).fetchone()
        require(known_market, "Market has no addressable listings in this checkpoint")
        db.execute("DELETE FROM addresses WHERE market!=?", [market])
    world_quality.session_tables(db, scoped=market is not None)
    db.execute("""
        CREATE TEMP TABLE review_events(
            market VARCHAR,code VARCHAR,category VARCHAR,reason VARCHAR,severity VARCHAR,endpoint VARCHAR,
            receipt BIGINT,ordinal INTEGER,session DATE,occurrences BIGINT,detail VARCHAR
        )
    """)
    db.execute("INSERT INTO review_events " + FINDING_EVENTS)
    db.execute("INSERT INTO review_events " + DATE_EVENTS)
    preview = None
    if market in (None, "US") and checkpoint["vintage"] == world_trade_dates.VINTAGE:
        preview = date_preview_events(db)
    groups = review_groups(db, since)
    calendar_unknown = world_quality.rows(db, """
        SELECT c.market,a.venue,coalesce(c.unknown_reason,'fewer_than_two_regular_bars') AS reason,
               count(*) AS histories
        FROM calendar_inputs c JOIN addresses a USING(market,code)
        LEFT JOIN calendar_bars b USING(id)
        WHERE c.unknown_reason IS NOT NULL OR b.regular<2
        GROUP BY ALL ORDER BY c.market,a.venue,reason
    """)
    duplicates = duplicate_summary(duplicate_report, since)
    summary = dict(
        responses=checkpoint["responses"], baseline_responses=since, diagnostic_groups=len(groups),
        affected_histories_excluding_duplicate_screen=db.execute(
            "SELECT count(DISTINCT (market,code)) FROM review_events"
        ).fetchone()[0],
        histories_with_new_receipts=db.execute("""
            SELECT count(DISTINCT (r.market,r.code)) FROM receipts r JOIN addresses a USING(market,code)
            WHERE r.id>?
        """, [since]).fetchone()[0],
        untouched_addressable_histories=db.execute("SELECT count(*) FROM addresses WHERE endpoints=0").fetchone()[0],
        unmapped_or_untested_calendar_histories=sum(group["histories"] for group in calendar_unknown),
        repeated_price_groups=duplicates["groups"], repeated_price_histories=duplicates["addresses"],
        repeated_price_groups_with_new_receipts=duplicates["groups_with_new_receipts"],
        repeated_price_cohorts=duplicates["cohorts"]["count"],
        repeated_price_cohorts_with_new_receipts=duplicates["cohorts"]["with_new_receipts"],
        reviewed_price_exclusions=preview["reviewed_price_exclusions"] if preview else 0,
    )
    return dict(report_version=VERSION, checkpoint=checkpoint, baseline=baseline["checkpoint"] if baseline else None,
                market=market, summary=summary, groups=groups,
                repeated_price_histories=duplicates, projection_lag_receipts=quality["projection_lag_receipts"],
                unknown_calendar_coverage=calendar_unknown, reviewed_trading_dates=preview,
                research_authorized=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first_year", type=int, help="First calendar year checked for duplicate price blocks")
    parser.add_argument("last_year", type=int, help="Last calendar year checked for duplicate price blocks")
    parser.add_argument("--market", help="Limit diagnostics to a request market")
    parser.add_argument("--database", type=Path, default=world_trade_dates.DEFAULT_DATABASE)
    parser.add_argument("--quality-snapshot", type=Path, default=world_trade_dates.DEFAULT_QUALITY)
    parser.add_argument("--baseline", type=Path, help="Earlier private verified quality snapshot")
    parser.add_argument("--out", type=Path, help="Write a new private queue with source evidence")
    args = parser.parse_args()
    try:
        quality = world_quality.read_snapshot(args.quality_snapshot)["report"]
        baseline = world_quality.read_snapshot(args.baseline)["report"] if args.baseline else None
        with duckdb.connect(str(args.database), read_only=True, config=CONFIG) as db:
            db.begin()
            result = build(db, quality, args.first_year, args.last_year, baseline=baseline, market=args.market)
        if args.out:
            record(args.out, result)
        print(json.dumps(result["summary"], sort_keys=True))
    except (OSError, ValueError, KeyError, TypeError, duckdb.Error) as exc:
        parser.exit(1, f"Could not build worldwide review queue ({exc})\n")


if __name__ == "__main__":
    main()
