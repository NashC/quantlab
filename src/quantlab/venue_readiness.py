"""Window-specific archive intake and calendar gates. No strategy authorization."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import duckdb
import exchange_calendars as xc

from quantlab import archive_matrix, rotation_dates, world_clean_dataset as clean
from quantlab import world_quality, world_trade_dates as dates, world_venue_calendar as pilot
from quantlab.codec import digest, json_bytes
from quantlab.explore_inputs import private_output
from quantlab.historian import require
from quantlab.records import record


def _calendar(row):
    market, code, _, _, venue, unit, isin = row[:7]
    if market == "US":
        return "XNYS" if (venue or "").strip().upper() in world_quality.VENUES and unit == "USD" else None
    address = market, code
    if (address in pilot.IDENTITIES and venue == market and isin == pilot.IDENTITIES[address]
            and unit == pilot.QUOTE_UNITS[address]):
        return pilot.VENUE_CALENDARS[market]
    return None


def _directory(db):
    # Keep inactive and reused addresses. Never choose an arbitrary identity for a shared ticker.
    return db.execute("""
        WITH directory AS (
          SELECT market,code,asset_class,population,venue,currency,isin,addressable,
                 count(*) OVER (PARTITION BY market,code) AS versions,
                 count(*) OVER (PARTITION BY market,upper(trim(isin))) AS uses
          FROM listings
        ), captures AS (
          SELECT market,code,countif(kind='eod'),countif(kind='div'),countif(kind='splits'),
                 countif(intake_state IS DISTINCT FROM 'STORED')
          FROM receipts WHERE kind IN ('eod','div','splits') GROUP BY market,code
        )
        SELECT d.*,coalesce(eod,0),coalesce(divs,0),coalesce(splits,0),coalesce(review,0),
               coalesce(f.blocked,false)
        FROM directory d LEFT JOIN captures AS c(market,code,eod,divs,splits,review)
        USING(market,code) LEFT JOIN (
            SELECT market,code,bool_or(severity='BLOCK') AS blocked FROM findings GROUP BY market,code
        ) f USING(market,code) WHERE asset_class IN ('ETF','Common Stock')
        ORDER BY market,code,population,asset_class,venue,currency,isin,addressable
    """).fetchall()


def _prices(db, market, codes, days):
    require(1 < len(days) <= 5000 and days == sorted(set(days)), "Invalid trading dates")
    return {code:(n,unique or 0,bad) for code,n,unique,bad in db.execute("""
        WITH cal AS (
          SELECT unnest(?::DATE[]) AS session, generate_subscripts(?::DATE[],1)::INT AS idx
        )
        SELECT code,count(*),bit_count(bitstring_agg(idx,1,5000)),
               countif(idx IS NULL OR (low>0 AND open_price BETWEEN low AND high
                         AND close_price BETWEEN low AND high AND adjusted_close>0 AND volume>0)
                         IS NOT TRUE)
        FROM prices JOIN receipts USING(id) LEFT JOIN cal USING(session)
        WHERE market=? AND kind='eod' AND code IN (SELECT unnest(?::VARCHAR[]))
          AND session BETWEEN ? AND ? GROUP BY code
    """, [days,days,market,codes,days[0],days[-1]]).fetchall()}


def screen(db, calendars):
    groups, results, totals = defaultdict(list), [], defaultdict(Counter)
    def finish(item, reason):
        item["gate"] = reason
        totals[item["market"]+"/"+item["asset_class"]][reason] += 1
    for row in _directory(db):
        market, code, asset, pop, venue, unit, isin, valid, versions, uses, *counts = row
        item = dict(market=market, code=code, asset_class=asset, population=pop,
                    venue=venue, quote_unit=unit, isin=isin,
                    receipts=counts[:3], review_receipts=counts[3], source_block=counts[4])
        results.append(item)
        calendar = _calendar(row)
        if not valid or not code or versions != 1:
            finish(item, "unresolved_address")
        elif not any(counts[:3]):
            finish(item, "not_collected")
        elif max(counts[:3]) > 1:
            finish(item, "duplicate_receipt")
        elif min(counts[:3]) == 0:
            finish(item, "partial_capture")
        elif not (isin or "").strip() or uses != 1:
            finish(item, "unresolved_identity")
        elif not calendar:
            finish(item, "venue_or_units_unverified")
        else:
            item["calendar"] = calendar
            groups[market,calendar].append(item)

    for (market,calendar), group in groups.items():
        days = calendars[calendar]
        coverage = _prices(db,market,[item["code"] for item in group],days)
        for item in group:
            n, unique, bad = coverage.get(item["code"], (0,0,0))
            item.update(observations=n, missing=len(days)-unique, invalid_or_extra=bad,
                        duplicate_or_extra=n-unique)
            if unique != len(days):
                finish(item, "calendar_gap" if n else "no_prices")
            elif n != len(days) or bad:
                finish(item, "invalid_or_duplicate")
            elif item["source_block"]:
                finish(item, "source_block")
            elif item["review_receipts"]:
                finish(item, "intake_review")
            else:
                finish(item, "needs_action_and_lifecycle_review")
    require(sum(c.total() for c in totals.values()) == len(results), "Unaccounted listing")
    review = Counter(r["population"] for r in results if r["gate"]=="needs_action_and_lifecycle_review")
    return dict(rows=results, totals=dict(totals), listings=len(results), review_population=review,
                state="SCREEN_ONLY", research_authorized=False, eligible_for_backtest=False)


def audit(source, window):
    days = rotation_dates.sessions(window)
    calendars = {"XNYS":days}
    for name in pilot.VENUE_CALENDARS.values():
        calendar = xc.get_calendar(name, start=days[0], end=days[-1])
        calendars[name] = [stamp.date().isoformat() for stamp in calendar.sessions_in_range(
            calendar.first_session,calendar.last_session) if days[0] <= stamp.date().isoformat() <= days[-1]]
    with archive_matrix._snapshot(source) as view:
        identity = archive_matrix._identity(view)
        with duckdb.connect(str(view["database"]),read_only=True,config=clean.CONFIG) as db:
            db.begin()
            report = screen(db,calendars)
        require(archive_matrix._identity(view)==identity,"Archive changed during review")
    report.update(schema=2,source=identity,window=window,calendars=calendars,
                  calendar_version=xc.__version__,receipt_order=["eod","div","splits"])
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start-year",type=int,default=2021)
    p.add_argument("--end-year",type=int,default=2025)
    p.add_argument("--out",type=Path)
    args = p.parse_args()
    data = audit(dict(database=dates.DEFAULT_DATABASE,quality=dates.DEFAULT_QUALITY),
                 dict(start_year=args.start_year,end_year=args.end_year))
    if args.out:
        record(private_output(args.out),data)
    print(json.dumps(dict(sha256=digest(json_bytes(data)),listings=data["listings"],
                          responses=data["source"]["checkpoint"]["responses"],
                          by_gate=sum(data["totals"].values(),Counter()),
                          review_population=data["review_population"],by_market=data["totals"],state=data["state"]),sort_keys=True))
