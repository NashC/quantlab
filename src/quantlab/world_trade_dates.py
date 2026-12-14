"""Preview or export the reviewed US fund trading-date exclusions."""

import argparse
import json
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

import duckdb

from quantlab import historian, world_database
from quantlab.codec import digest, json_bytes
from quantlab.records import record
from quantlab.world_quality import rows

RULE_VERSION = 1
VINTAGE = "2026-12-13"
SOURCE_SHA256 = "b9eda460490b86b77271bb365c51bfbf6f1c273e17cc4120c98a5007c73251cf"


@dataclass(frozen=True)
class TradingDates:
    code: str
    name: str
    isin: str | None
    first_trade: date | None
    last_trade: date
    sources: tuple[str, ...]


RULES = (
    TradingDates("AQGX", "Starboard Investment Trust", None, None, date(2023, 3, 30),
                 ("https://infomemo.theocc.com/infomemos?number=52105",)),
    TradingDates("CTRU", "ARK Transparency ETF", "US00214Q8805", None, date(2022, 7, 26),
                 ("https://www.sec.gov/Archives/edgar/data/1579982/000110465922080847/tm2221379d1_497.htm",)),
    TradingDates("DVXV", "WEBs Defined Volatility XLV ETF", "US87166N8175", None, date(2026, 8, 26),
                 ("https://www.sec.gov/Archives/edgar/data/1580843/000121390026090266/ea0302118-01_497.htm",
                  "https://www.nasdaqtrader.com/content/newsalerts/2025/InfoCircular/DVXV_Circular_NQ.pdf")),
    TradingDates("FEMA", "Procure Disaster Recovery Strategy ETF", "US74280R3049",
                 date(2022, 6, 1), date(2024, 10, 17),
                 ("https://www.nasdaqtrader.com/TraderNews.aspx?id=ETA2022-53",
                  "https://www.sec.gov/Archives/edgar/data/1727398/000089418922008828/R2.htm",
                  "https://procureetfs.com/wp-content/uploads/2024/10/Disaster-Recovery-ETF-to-Close-Press-Release.pdf")),
)


def classify(session, rule):
    if rule.first_trade is not None and session < rule.first_trade:
        return "before_first_trade"
    if session > rule.last_trade:
        return "after_last_trade"
    return None


def review(db, *, include_prices=False):
    """Bind each exclusion to the reviewed directory identity and original row."""
    world_database.check_schema(db)
    (checkpoint,) = db.execute("SELECT * FROM checkpoint").fetchall()
    historian.require(checkpoint[:3] == (VINTAGE, world_database.SCHEMA, world_database.SCREEN_VERSION)
                      and checkpoint[4] == SOURCE_SHA256, "Use the reviewed projection checkpoint")
    historian.require(checkpoint[5] == world_database.table_checks(db), "Projection table checks failed")
    report = dict(rule_version=RULE_VERSION, vintage=VINTAGE, responses=checkpoint[3],
                  projection_key=world_database._projection_key(checkpoint), source_sha256=SOURCE_SHA256,
                  research_authorized=False, histories=[])
    for rule in RULES:
        identity = db.execute("""
            SELECT name,isin,population FROM listings WHERE market='US' AND code=? AND addressable
        """, [rule.code]).fetchall()
        historian.require(identity == [(rule.name, rule.isin, "delisted")], f"Directory identity changed for {rule.code}")
        prices = rows(db, """
            SELECT id AS receipt,ordinal,session,sha256,open_price,high,low,close_price,adjusted_close,volume
            FROM world_prices WHERE market='US' AND code=? ORDER BY session,ordinal
        """, [rule.code])
        historian.require(prices, f"Missing source prices for {rule.code}")
        excluded = []
        retained = []
        for price in prices:
            reason = classify(price["session"], rule)
            if reason:
                excluded.append(dict(price, reason=reason))
            else:
                retained.append(price)
        history = dict(**asdict(rule), market="US", source_rows=len(prices), retained_rows=len(retained),
                       excluded_rows=len(excluded),
                       before_first_trade=sum(p["reason"] == "before_first_trade" for p in excluded),
                       after_last_trade=sum(p["reason"] == "after_last_trade" for p in excluded),
                       source_rows_sha256=digest(json_bytes(prices)),
                       excluded_keys=[{k: p[k] for k in ("receipt", "ordinal", "session", "sha256", "reason")}
                                      for p in excluded])
        if include_prices:
            history.update(retained_prices=retained, excluded_prices=excluded)
        report["histories"].append(history)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path,
                        default=world_database.DEFAULT / f"world-{VINTAGE}-v{world_database.SCHEMA}.duckdb")
    parser.add_argument("--out", type=Path, help="Write a new private export with both retained and excluded rows")
    args = parser.parse_args()
    try:
        with duckdb.connect(str(args.database), read_only=True) as db:
            result = review(db, include_prices=args.out is not None)
        if args.out is not None:
            record(args.out, result)
        summary = {h["code"]: {k: h[k] for k in ("source_rows", "retained_rows", "excluded_rows",
                                                "before_first_trade", "after_last_trade")}
                   for h in result["histories"]}
        print(json.dumps(dict(checkpoint=result["source_sha256"], histories=summary), indent=2))
    except (OSError, ValueError, duckdb.Error) as exc:
        parser.exit(1, f"Could not apply reviewed trading dates ({exc})\n")


if __name__ == "__main__":
    main()
