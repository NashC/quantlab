"""Offline listing-market coverage. No FX conversion, study approval or universe inference."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date
import json
from pathlib import Path

import duckdb
import exchange_calendars

from quantlab import historian as h, world_quality as quality, world_trade_dates as dates
from quantlab import world_venue_calendar as pilot
from quantlab.world_clean_dataset import CONFIG

SOURCE = h.ROOT / f"{dates.VINTAGE}.sqlite"


def _countries(source, expected):
    with closing(h.connection(source.absolute())) as archive:
        row = archive.execute("SELECT original_zlib,sha256 FROM responses WHERE job='exchanges'").fetchone()
        h.require(row and row[1] == expected, "Wrong exchange receipt for this checkpoint")
        entries = h.original(*row)
    h.require(entries and not h.issues("exchanges", entries)
              and len({r["Code"] for r in entries}) == len(entries), "Invalid market directory")
    def country(r):
        for field in ("CountryISO2", "CountryISO3", "Country"):
            value = r.get(field)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return "Unknown"
    return {r["Code"]:country(r) for r in entries}


def _calendar(row):
    key = row["market"],row["code"]
    if row["market"] == "US" and row["venue"].strip().upper() in quality.VENUES:
        return "XNYS"
    if (key in pilot.IDENTITIES and row["venue"] == row["market"]
            and pilot.IDENTITIES[key] == row["isin"] and pilot.QUOTE_UNITS[key] == row["currency"]
            and row["population"] == "active"):
        return pilot.VENUE_CALENDARS[row["market"]]
    return None


def _inventory(db, countries, year, market):
    # Count each address once. Never borrow arbitrary fields from colliding listings.
    records = quality.rows(db, """
        WITH directory AS (
            SELECT market,code,count(*) identities,
                   CASE WHEN count(*)=1 THEN max(isin) END isin,
                   CASE WHEN count(*)=1 THEN max(venue) END venue,
                   CASE WHEN count(*)=1 THEN max(currency) END currency,
                   CASE WHEN count(*)=1 THEN max(population) END population
            FROM listings WHERE addressable AND (? IS NULL OR market=?)
            GROUP BY market,code HAVING bool_or(asset_class='ETF')
        ), bars AS (
            SELECT r.market,r.code,count(*) observations,
                   countif(NOT coalesce(p.close_price>0 AND p.adjusted_close>0,false)) invalid,
                   list(DISTINCT p.session) observed
            FROM prices p JOIN receipts r USING(id) JOIN directory d USING(market,code)
            WHERE p.session BETWEEN ? AND ? GROUP BY r.market,r.code
        )
        SELECT d.*, c.screen_status,c.price_rows,c.dividend_rows,c.split_rows,
               b.observations,b.invalid,b.observed
        FROM directory d LEFT JOIN coverage c USING(market,code)
        LEFT JOIN bars b USING(market,code) ORDER BY market,code
    """, [market, market, date(year,1,1), date(year,12,31)])
    calendars = {}
    for row in records:
        row["country"] = countries.get(row["market"], "Unknown")
        for key in ("venue","currency","population"):
            row[key] = row[key] or "Unknown"
        reasons = []
        if row["country"] == "Unknown":
            reasons.append("listing_country_unknown")
        if row["identities"] != 1 or not (row["isin"] or "").strip():
            reasons.append("identity_unresolved")
        for kind in ("price","dividend","split"):
            if row[kind+"_rows"] is None:
                reasons.append("missing_"+kind+"_response")
        if row["screen_status"] != "SCREENED":
            reasons.append(row["screen_status"] or "UNSTARTED")
        if row["market"] != "US":
            reasons.append("foreign_panel_not_supported")
        if row["currency"] != "USD":
            reasons.append("quote_units_or_fx_unverified")
        observed = set(row.pop("observed") or [])
        row["observations"] = row["observations"] or 0
        row["invalid"] = row["invalid"] or 0
        row["duplicates"] = row["observations"] - len(observed)
        calendar = _calendar(row)
        row.update(calendar=calendar, missing_sessions=None, extra_sessions=None)
        if calendar is None:
            reasons.append("calendar_unverified")
        else:
            if row["market"] != "US":
                reasons.append("provisional_calendar_only")
            if calendar not in calendars:
                cal = exchange_calendars.get_calendar(calendar,start=date(year,1,1),end=date(year,12,31))
                calendars[calendar] = {s.date() for s in cal.sessions}
            expected = calendars[calendar]
            row.update(missing_sessions=len(expected-observed), extra_sessions=len(observed-expected))
        reasons.extend(k for k in ("duplicates","invalid","missing_sessions","extra_sessions") if row[k])
        row.update(reasons=reasons, candidate=not reasons)
    return records


def build(database, snapshot, source, year, market=None, details=False):
    h.require(type(year) is int and 2011<=year<=2025, "Select a completed year from 2011–2025")
    h.require(market is None or h.MARKET.fullmatch(market), "Invalid market")
    report = quality.read_snapshot(snapshot)["report"]
    h.require(report["report_version"] == quality.VERSION and report["research_authorized"] is False,
              "Unsupported quality report")
    with duckdb.connect(str(database),read_only=True, config=CONFIG) as db:
        db.begin()
        checkpoint = dates.verified_checkpoint(db,report)
        lineage,_ = quality.receipt_lineage(db,through=checkpoint["responses"])
        h.require(lineage == report["checkpoint"]["receipt_lineage_sha256"],"Different receipt history")
        checkpoint["receipt_lineage_sha256"] = lineage
        exchange, = db.execute("SELECT sha256 FROM receipts WHERE job='exchanges'").fetchall()
        countries = _countries(source,exchange[0])
        h.require(market is None or market in countries, "Unknown listing market in this checkpoint")
        records = _inventory(db,countries,year,market)
        omitted, = db.execute("""SELECT count(*) FROM listings
            WHERE asset_class='ETF' AND NOT addressable AND (? IS NULL OR market=?)""",[market,market]).fetchone()
    groups = defaultdict(Counter)
    for r in records:
        counts = groups[(r["country"],r["market"],r["venue"],r["currency"])]
        counts["addresses"] += 1
        counts["complete_responses"] += int(all(r[k+"_rows"] is not None for k in ("price","dividend","split")))
        counts["calendar_mapped"] += int(bool(r["calendar"]))
        counts["observed"] += int(bool(r["observations"]))
        counts["candidates"] += int(r["candidate"])
        counts.update(r["reasons"])
    h.require(len({(r["market"],r["code"]) for r in records}) == len(records),
              "Duplicate ETF address in coverage")
    result = dict(state="COVERAGE_ONLY",research_authorized=False,checkpoint=checkpoint,
                  calendar_version=exchange_calendars.__version__,year=year,market=market,
                  scope="Listing market country, not fund domicile. Full-year gaps include dates outside listing life. "
                        "Foreign calendar gaps are provisional diagnostics only. Candidates require separate panel and event checks. No foreign performance scoring.",
                  unaddressable_etf_rows=omitted,addresses=len(records), candidates=sum(r["candidate"] for r in records),
                  groups=[dict(country=a,market=b,venue=c,currency=d,counts=counts)
                          for (a,b,c,d),counts in sorted(groups.items())])
    if details:
        result["instruments"] = records
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database",type=Path,default=dates.DEFAULT_DATABASE)
    parser.add_argument("--snapshot",type=Path,default=dates.DEFAULT_QUALITY)
    parser.add_argument("--source",type=Path,default=SOURCE)
    parser.add_argument("--year",type=int,default=2025)
    parser.add_argument("--market")
    parser.add_argument("--details",action="store_true")
    print(json.dumps(build(**vars(parser.parse_args())),sort_keys=True,allow_nan=False))


if __name__ == "__main__":
    main()
