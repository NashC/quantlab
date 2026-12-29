"""Screen verified worldwide histories for repeated blocks of varied OHLC."""

import argparse
import json
from datetime import date
from pathlib import Path

import duckdb

from quantlab import world_database, world_quality
from quantlab.historian import require
from quantlab.records import record
from quantlab.world_trade_dates import DEFAULT_DATABASE, DEFAULT_QUALITY


MATCHES = """
WITH blocks AS (
    SELECT r.market, r.code, p.id AS receipt,
           min(p.session) AS first_session, max(p.session) AS last_session, count(*) AS observations,
           sha256(string_agg(
               to_json(struct_pack(session:=p.session, o:=p.open_price, h:=p.high, l:=p.low,
                                   c:=p.close_price)), '' ORDER BY p.session)) AS signature
    FROM prices p JOIN receipts r USING (id)
    WHERE p.session >= ? AND p.session < ? AND (? IS NULL OR r.market = ?)
      AND p.low > 0 AND p.low <= least(p.open_price,p.close_price)
      AND p.high >= greatest(p.open_price,p.close_price) AND p.volume >= 0
      AND p.open_price IS NOT NULL AND p.close_price IS NOT NULL
    GROUP BY r.market, r.code, p.id
    HAVING count(*) >= 35 AND count(*) = count(DISTINCT p.session)
       AND count(DISTINCT p.close_price) >= 20

)
SELECT first_session, last_session, observations, signature,
       list(struct_pack(market:=market, code:=code, receipt:=receipt)
            ORDER BY market, code, receipt) AS members
FROM blocks GROUP BY first_session, last_session, observations, signature
HAVING count(DISTINCT (market, code)) > 1
ORDER BY first_session, signature
"""


def scan(db, quality, first_year, last_year, market=None):
    require(1 <= first_year <= last_year < 9999, "Invalid scan year range")
    world_database.check_schema(db)
    (saved,) = db.execute("SELECT * FROM checkpoint").fetchall()
    checkpoint = quality["checkpoint"]
    identity = ("vintage", "schema", "screen_version", "responses", "source_sha256")
    require(quality.get("projection_verified") is True
            and quality.get("report_version") == world_quality.VERSION
            and tuple(checkpoint[key] for key in identity) == saved[:5]
            and checkpoint.get("projection_key") == world_database._projection_key(saved),
            "Duplicate-block scan needs the current replay-verified quality snapshot")
    require(world_database.table_checks(db) == saved[5], "Projection table checks failed")
    lineage, _ = world_quality.receipt_lineage(db)
    require(lineage == checkpoint["receipt_lineage_sha256"], "Quality snapshot has different receipt history")
    groups = []
    start, stop = date(first_year, 1, 1), date(last_year + 1, 1, 1)
    # Use the same observed session grid for both sides of a possible match.
    days = [row[0] for row in db.execute("""
        SELECT DISTINCT session FROM prices JOIN receipts USING(id)
        WHERE session>=? AND session<? AND (? IS NULL OR market=?) ORDER BY session
    """, [start, stop, market, market]).fetchall()]
    for offset in range(0, len(days) - 34, 21):
        end = days[offset + 63] if offset + 63 < len(days) else stop
        matches = world_quality.rows(db, MATCHES, [days[offset], end, market, market])
        anchor = days[offset]
        quarter = date(anchor.year, 1 + 3 * ((anchor.month - 1) // 3), 1)
        groups.extend(dict(window_start=anchor, quarter=quarter, **group) for group in matches)
        if offset + 63 >= len(days):
            break
    addresses = {(member["market"], member["code"]) for group in groups for member in group["members"]}
    return dict(report_version=2, checkpoint=checkpoint, first_year=first_year, last_year=last_year,
                market=market, research_authorized=False, groups=groups,
                counts=dict(groups=len(groups), addresses=len(addresses),
                            matched_observations=sum(g["observations"] * len(g["members"]) for g in groups)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first_year", type=int)
    parser.add_argument("last_year", type=int)
    parser.add_argument("--market")
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--quality-snapshot", type=Path, default=DEFAULT_QUALITY)
    parser.add_argument("--out", type=Path, help="Write private match groups with receipt IDs")
    args = parser.parse_args()
    try:
        quality = world_quality.read_snapshot(args.quality_snapshot)["report"]
        config = {"threads": 2, "memory_limit": "1GB", "preserve_insertion_order": False,
                  "max_temp_directory_size": "2GB"}
        with duckdb.connect(str(args.database), read_only=True, config=config) as db:
            db.begin()
            result = scan(db, quality, args.first_year, args.last_year, args.market)
        if args.out:
            record(args.out, result)
        print(json.dumps({"responses": result["checkpoint"]["responses"], **result["counts"]}))
    except (OSError, ValueError, KeyError, TypeError, duckdb.Error) as exc:
        parser.exit(1, f"Could not scan duplicate price blocks ({exc})\n")


if __name__ == "__main__":
    main()
