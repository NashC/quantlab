"""Read-only inventory for the frozen 2024–25 stock window. Never authorizes trades."""
from collections import Counter
from datetime import date
import json

import duckdb

from quantlab import archive_matrix, explore, pilot_projection, world_database, world_quality
from quantlab import world_clean_dataset as clean, world_trade_dates as dates
from quantlab.historian import require


def sessions():
    days = explore.sessions_for(date(2023, 12, 29), date(2025, 12, 31))
    require(len(days) == 503, "Unexpected stock calendar")
    return days


def _pin(db, report):
    """Verify the current replay first, then hide every later receipt and child row."""
    require(report["report_version"] == world_quality.VERSION and
            report["research_authorized"] is False, "Unsupported quality report")
    current = dates.verified_checkpoint(db, report)
    n = pilot_projection.COUNT
    require(current["responses"] >= n, "Archive predates stock checkpoint")
    full, prefix = world_quality.receipt_lineage(db, prior_count=n)
    require(full == report["checkpoint"]["receipt_lineage_sha256"] and
            prefix == pilot_projection.LINEAGE, "Receipt lineage mismatch")
    # Qualify the original catalog to avoid recursive resolution of temp views.
    catalog = db.execute("SELECT current_database()").fetchone()[0].replace('"', '""')
    for table in world_database.IMMUTABLE:
        db.execute(f'CREATE TEMP VIEW {table} AS SELECT * FROM "{catalog}".main.{table} WHERE id <= {n}')
    require(db.execute("SELECT count(*) FROM receipts").fetchone() == (n,),
            "Incomplete stock checkpoint")
    require(db.execute("""SELECT kind FROM receipts WHERE market='US'
        AND kind IN ('active','delisted') ORDER BY kind""").fetchall() ==
        [("active",), ("delisted",)], "Incomplete US directory")
    return dict(vintage=current["vintage"], responses=n, receipt_lineage_sha256=prefix)


def _prepare(db, days):
    """Reconcile all directory rows before restricting the costlier event review."""
    require(1 < len(days) <= 503 and days == sorted(set(days)), "Invalid stock calendar")
    db.execute("""CREATE TEMP TABLE stock_directory AS
        WITH listings_us AS (
            SELECT *, count(*) OVER (PARTITION BY upper(trim(code))) AS names,
                   count(*) OVER (PARTITION BY upper(trim(isin))) AS uses
            FROM listings WHERE market='US'
        ), deliveries AS (
            SELECT code, count(*) FILTER (kind='eod') AS eod,
                   bool_and((job='eod US '||code AND regexp_full_match(sha256,'[a-f0-9]{64}')
                       AND source_rows>=? AND ((intake_state='STORED' AND try(json(issues))='{}')
                       OR (intake_state='REVIEW' AND regexp_full_match(try(json(issues))::VARCHAR,
                       '[{]"zero_volume":[1-9][0-9]*[}]')))) IS TRUE) FILTER(kind='eod') AS price_ok,
                   count(*) FILTER (kind='div') AS divs,
                   count(*) FILTER (kind='splits') AS splits
            FROM receipts WHERE market='US' GROUP BY code
        ), rejected AS (
            SELECT DISTINCT code, true AS bad_source FROM rejects JOIN receipts USING(id)
            WHERE market='US' AND kind IN ('eod','div','splits')
        )
        SELECT population, code, addressable, names, isin, uses, currency, venue,
               coalesce(eod,0) eod, coalesce(divs,0) divs, coalesce(splits,0) splits, bad_source, price_ok
        FROM listings_us LEFT JOIN deliveries USING(code) LEFT JOIN rejected USING(code)
        WHERE asset_class='Common Stock'""",[len(days)])
    # Use a compact bitmap like stock_coverage._window. Keep full OHLCV checks
    # and count unexpected sessions separately from duplicated expected dates.
    db.execute("""CREATE TEMP VIEW stock_window AS
        SELECT r.code, p.session, close_price, adjusted_close, volume, coalesce(
            low>0 AND open_price BETWEEN low AND high AND close_price BETWEEN low AND high
            AND adjusted_close>0 AND volume>0, false) AS valid
        FROM prices p JOIN receipts r USING(id)
        WHERE r.market='US' AND r.kind='eod'""")
    rows = db.execute("""WITH calendar AS (
            SELECT unnest(?::DATE[]) AS session, generate_subscripts(?::DATE[],1)::INT AS idx
        ), bars AS (
            SELECT code, count(*) n, count(idx) on_calendar,
                   coalesce(bit_count(bitstring_agg(idx,1,503)),0) unique_dates,
                   count(*) FILTER (NOT valid) invalid
            FROM stock_window LEFT JOIN calendar USING(session)
            WHERE session BETWEEN ? AND ? GROUP BY code
        )
        SELECT d.*, coalesce(n,0), coalesce(on_calendar,0), coalesce(unique_dates,0), coalesce(invalid,0)
        FROM stock_directory d LEFT JOIN bars USING(code) ORDER BY population,code""",
        [days, days, days[0], days[-1]]).fetchall()
    counts = {p: dict(listings=0, complete_prices=0, preliminary=0,
                      first_exclusion=Counter(), all_exclusions=Counter())
              for p in ("active", "delisted")}
    scope = []
    for pop, code, valid, names, isin, uses, currency, venue, eod, div, splits, rejects, price_ok, n, on, unique, bad in rows:
        require(pop in counts, "Invalid US directory population")
        bucket = counts[pop]
        bucket["listings"] += 1
        reasons = []
        if not valid or not code:
            reasons.append("unaddressable")
        elif names != 1:
            reasons.append("ambiguous_code")
        else:
            for endpoint, count in (("eod", eod), ("div", div), ("splits", splits)):
                if count != 1:
                    reasons.append(("missing_" if count == 0 else "duplicate_") + endpoint)
            if not n:
                reasons.append("no_bars")
            else:
                if unique != len(days):
                    reasons.append("missing_sessions")
                if n != on:
                    reasons.append("off_calendar")
                if unique != on:
                    reasons.append("duplicate_sessions")
                if bad:
                    reasons.append("invalid_bar")
                if eod == 1 and n == unique == len(days) and not bad:
                    bucket["complete_prices"] += 1
            if eod==1 and n and unique==len(days) and not price_ok:
                reasons.append("unreviewed_price_receipt")
            if rejects:
                reasons.append("rejected_source_rows")
            if not (isin or "").strip():
                reasons.append("missing_isin")
            elif uses != 1:
                reasons.append("shared_isin")
            if currency != "USD":
                reasons.append("non_usd")
            if (venue or "").strip().upper() not in world_quality.VENUES:
                reasons.append("unsupported_venue")
        if reasons:
            bucket["first_exclusion"][reasons[0]] += 1
            bucket["all_exclusions"].update(reasons)
        else:
            scope.append(code)
            bucket["preliminary"] += 1
    # Materialize only complete candidates for the action pass. Retaining the
    # entire OTC and partial-history panel in RAM exceeds the Mac memory limit.
    db.execute("CREATE TEMP TABLE stock_scope AS SELECT unnest(?::VARCHAR[]) AS code", [scope])
    db.execute("""CREATE TEMP TABLE stock_bars AS SELECT w.* FROM stock_window w
        JOIN stock_scope USING(code) WHERE session BETWEEN ? AND ? ORDER BY code,session""",
        [days[0], days[-1]])
    return counts


def audit(source=None):
    from quantlab import stock_archive_actions
    if source is None:
        source = dict(database=dates.DEFAULT_DATABASE, quality=dates.DEFAULT_QUALITY)
    days = sessions()
    with archive_matrix._snapshot(source) as view:
        report = world_quality.read_snapshot(view["quality"])["report"]
        with duckdb.connect(str(view["database"]), read_only=True, config=clean.CONFIG) as db:
            db.begin()
            checkpoint = _pin(db, report)
            populations = _prepare(db, days)
            stock_archive_actions.classify(db)
            return _summary(db, checkpoint, days, populations)


def _summary(db, checkpoint, days, populations):
    total = sum(v["listings"] for v in populations.values())
    preliminary = sum(v["preliminary"] for v in populations.values())
    for bucket in populations.values():
        require(sum(bucket["first_exclusion"].values()) + bucket["preliminary"] == bucket["listings"],
                "Stock exclusions do not reconcile")
    rows = db.execute("""SELECT s.code,r.code,action_state,action_reasons
        FROM stock_scope s FULL JOIN stock_action_review r USING(code) ORDER BY s.code""").fetchall()
    require(len(rows) == preliminary and len({r[0] for r in rows}) == preliminary and
            all(a == b and a and state in ("NO_ACTIONS", "UNRESOLVED", "REVIEW_TERMS")
                for a,b,state,_ in rows), "Mismatched action inventory")
    columns = ("dividends", "splits", "missing_terms", "overlaps", "unexplained",
               "missing_marks", "receipt_errors", "empty_endpoints")
    sums = db.execute("SELECT " + ",".join(f'coalesce(sum("{k}"),0)' for k in columns)
                      + " FROM stock_action_review").fetchone()
    return dict(state="INVENTORY_ONLY", research_authorized=False, checkpoint=checkpoint,
                first=days[0], last=days[-1], sessions=len(days), populations=populations,
                evaluated=total, complete_prices=sum(b["complete_prices"] for b in populations.values()),
                preliminary=preliminary, excluded_before_actions=total-preliminary,
                actions=dict(states=Counter(r[2] for r in rows),
                             affected_listings=Counter(k for *_, reasons in rows for k in set(reasons)),
                             totals=dict(zip(columns, sums, strict=True))),
                blocked=total, runnable=0,
                unverified=["dated_identity", "historical_membership", "independent_actions", "exit_proceeds"])


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=dates.DEFAULT_DATABASE)
    parser.add_argument("--quality", type=Path, default=dates.DEFAULT_QUALITY)
    print(json.dumps(audit(vars(parser.parse_args())), sort_keys=True, indent=2))
