"""Check quality coverage for non-US histories received after a verified baseline."""

import argparse
import json
import sys
from pathlib import Path

import duckdb

from quantlab import historian as h, world_database as world, world_quality as quality


def build(database, *, previous, current, recheck_tables=False):
    """Compare verified quality reports on one read-only projection transaction.

    Maintenance has just checked the tables and generated the current report.
    A standalone caller rechecks the tables and both receipt fingerprints.
    """
    h.require(all(report.get("projection_verified") is True and report.get("report_version") == quality.VERSION
                  for report in (previous, current)), "Verified quality reports required")
    baseline, checkpoint = previous["checkpoint"], current["checkpoint"]
    first, last = baseline["responses"], checkpoint["responses"]
    identity = ("vintage", "schema", "screen_version")
    h.require(type(first) is int and type(last) is int and 0 <= first <= last
              and all(baseline[k] == checkpoint[k] for k in identity)
              and (first != last or baseline == checkpoint), "Incompatible venue coverage baseline")

    config = {"threads": 2, "memory_limit": "1GB", "max_temp_directory_size": "0MB"}
    with duckdb.connect(str(database), read_only=True, config=config) as db:
        db.begin()
        world.check_schema(db)
        (saved,) = db.execute("SELECT * FROM checkpoint").fetchall()
        fields = (*identity, "responses", "source_sha256")
        h.require(tuple(checkpoint[k] for k in fields) == saved[:5]
                  and checkpoint["projection_key"] == world._projection_key(saved),
                  "Quality report does not match venue coverage projection")
        if recheck_tables:
            h.require(world.table_checks(db) == saved[5], "Projection table checks failed")
            current_lineage, baseline_lineage = quality.receipt_lineage(db, prior_count=first, through=last)
            h.require(current_lineage == checkpoint["receipt_lineage_sha256"],
                      "Current quality report has different receipt history")
        else:
            baseline_lineage, _ = quality.receipt_lineage(db, through=first)
        h.require(baseline_lineage == baseline["receipt_lineage_sha256"], "Venue baseline has different receipt history")

        result = dict(report_version=1, baseline=baseline, checkpoint=checkpoint,
                      projection_lag_receipts=current["projection_lag_receipts"], new_receipts=last-first,
                      new_non_us_history_receipts=0, research_authorized=False, venues=[],
                      unknown_calendar_coverage=[], action_coverage=[])
        if first == last:
            return dict(result, state="waiting_for_new_receipts")

        db.execute("""
            CREATE TEMP TABLE venue_cohort AS
            WITH new_history AS (
                SELECT market,code,count(*) AS new_history_receipts FROM receipts
                WHERE id>? AND market!='US' AND code IS NOT NULL GROUP BY ALL
            )
            SELECT n.*,NOT EXISTS (
                SELECT 1 FROM receipts r WHERE r.id<=? AND r.market=n.market AND r.code=n.code
            ) AS newly_started
            FROM new_history n
        """, [first, first])
        receipts, = db.execute("SELECT coalesce(sum(new_history_receipts),0) FROM venue_cohort").fetchone()
        if not receipts:
            return dict(result, state="no_new_non_us_histories")

        db.execute(quality.DIRECTORY)
        db.execute("""
            DELETE FROM addresses a WHERE NOT EXISTS (
                SELECT 1 FROM venue_cohort c WHERE c.market=a.market AND c.code=a.code
            )
        """)
        h.require(not db.execute("SELECT 1 FROM venue_cohort ANTI JOIN addresses USING(market,code) LIMIT 1").fetchone(),
                  "New history lacks an addressable listing")
        quality.session_tables(db, scoped=True)
        result.update(state="reported", new_non_us_history_receipts=receipts,
                      venues=venue_counts(db), unknown_calendar_coverage=unknown_calendar_counts(db),
                      action_coverage=action_counts(db))
        return result


def venue_counts(db):
    return quality.rows(db, """
        WITH missing AS (SELECT id,sum(missing_sessions)::BIGINT AS n FROM gaps GROUP BY id)
        SELECT a.market,nullif(a.venue,'') AS venue,a.asset_class,count(*) AS addresses,
               countif(n.newly_started) AS newly_started,sum(n.new_history_receipts)::BIGINT AS new_history_receipts,
               countif(a.endpoints=3) AS complete,countif(a.endpoints<3) AS partial,
               countif(a.screen_status='BLOCK') AS blocked,countif(a.screen_status='REVIEW') AS review,
               countif(a.screen_status='SCREENED') AS screened,
               count(b.id) AS calendar_mapped,count(*) FILTER (WHERE b.regular>=2) AS tested,
               count(*) FILTER (WHERE b.id IS NULL OR b.regular<2) AS unknown,
               CASE WHEN countif(b.regular>=2)>0 THEN coalesce(sum(m.n),0)::BIGINT END AS missing_sessions,
               sum(b.outside)::BIGINT AS off_calendar_bars
        FROM addresses a JOIN venue_cohort n USING(market,code) JOIN calendar_inputs c USING(market,code)
        LEFT JOIN calendar_bars b USING(id) LEFT JOIN missing m USING(id)
        GROUP BY ALL ORDER BY a.market,venue,a.asset_class
    """)


def unknown_calendar_counts(db):
    return quality.rows(db, """
        SELECT a.market,nullif(a.venue,'') AS venue,a.asset_class,
               coalesce(c.unknown_reason,'fewer_than_two_regular_bars') AS reason,count(*) AS addresses
        FROM addresses a JOIN calendar_inputs c USING(market,code) LEFT JOIN calendar_bars b USING(id)
        WHERE c.unknown_reason IS NOT NULL OR b.regular<2
        GROUP BY ALL ORDER BY a.market,venue,a.asset_class,reason
    """)


def action_counts(db):
    return quality.rows(db, """
        SELECT e.market,nullif(a.venue,'') AS venue,a.asset_class,e.kind,count(*) AS normalized_events,
               countif(e.coverage='price_pending') AS price_pending,
               countif(e.coverage='no_normalized_prices') AS no_normalized_prices,
               countif(e.coverage='outside_price_span') AS outside_price_span,
               countif(e.coverage='inside_price_span' AND u.id IS NULL) AS matched_price_date,
               count(u.id) AS unmatched_price_date,
               count(*) FILTER (WHERE u.timing='calendar_unknown') AS unmatched_calendar_unknown,
               count(*) FILTER (WHERE u.timing='outside_regular_session') AS unmatched_outside_regular_session,
               count(*) FILTER (WHERE u.timing='regular_session_without_bar') AS unmatched_regular_session_without_bar
        FROM dated_actions e JOIN addresses a USING(market,code) LEFT JOIN unmatched_actions u USING(id,ordinal)
        GROUP BY ALL ORDER BY e.market,venue,a.asset_class,e.kind
    """)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", required=True, type=Path, help="Private verified baseline quality snapshot")
    parser.add_argument("--current", required=True, type=Path, help="Private verified current quality snapshot")
    parser.add_argument("--database", type=Path, help="DuckDB file matching the current snapshot")
    args = parser.parse_args()
    try:
        previous, current = (quality.read_snapshot(path)["report"] for path in (args.previous, args.current))
        vintage = current["checkpoint"]["vintage"]
        database = args.database or world.DEFAULT / f"world-{vintage}-v{world.SCHEMA}.duckdb"
        report = build(database, previous=previous, current=current, recheck_tables=True)
    except (OSError, ValueError, KeyError, TypeError, duckdb.Error) as exc:
        print(f"Could not check venue quality coverage ({exc})", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
