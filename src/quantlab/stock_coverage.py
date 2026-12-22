"""P82.1. Read-only US common stock inventory. Never certifies historical membership."""
from collections import Counter
import json

import duckdb

from quantlab import archive_matrix, rotation_dates, world_clean_dataset as clean
from quantlab import world_quality, world_trade_dates as dates
from quantlab.historian import require


def _inventory(db):
    listings = db.execute("""
        WITH directory AS (
          SELECT *, count(*) OVER (PARTITION BY code) AS identities,
                 count(*) OVER (PARTITION BY upper(trim(isin))) AS uses
          FROM listings WHERE market='US'
        ), responses AS (
          SELECT code, count(*) FILTER (kind='eod') AS prices,
                 count(*) FILTER (kind='div') AS dividends,
                 count(*) FILTER (kind='splits') AS splits
          FROM receipts WHERE market='US' GROUP BY code
        )
        SELECT population, code, addressable, identities, isin, uses, currency, venue,
               coalesce(prices,0),coalesce(dividends,0),coalesce(splits,0)
        FROM directory LEFT JOIN responses USING(code)
        WHERE asset_class='Common Stock'
    """).fetchall()
    populations = {k: Counter() for k in ("active", "delisted")}
    codes = {}
    for pop, code, valid, identities, isin, uses, ccy, venue, *counts in listings:
        require(pop in populations, "Unexpected directory population")
        bucket = populations[pop]
        bucket["listings"] += 1
        if not valid or not code:
            bucket["unaddressable"] += 1
        elif identities != 1:
            bucket["ambiguous_code"] += 1
        else:
            bucket["unique_code"] += 1
            for name, count in zip(("eod","div","splits"),counts,strict=True):
                if count != 1:
                    bucket["missing_" + name if not count else "duplicate_" + name] += 1
            identity = bool((isin or "").strip()) and uses == 1
            if not identity:
                bucket["missing_or_shared_isin"] += 1
            complete = counts == [1,1,1]
            bucket["three_responses"] += int(complete)
            codes[code] = (pop, complete and identity and ccy == "USD"
                           and (venue or "").strip().upper() in world_quality.VENUES)
    return populations, codes


def _window(db, days, codes, entry):
    # A compact session bitmap detects duplicates masking gaps without materializing
    # a listing × date cross product. Ignore rows outside the requested window.
    require(1 < len(days) <= 5000, "Unsupported session count")
    bars = db.execute("""
        WITH calendar AS (
          SELECT unnest(?::DATE[]) AS session, generate_subscripts(?::DATE[],1)::INT AS idx
        )
        SELECT r.code, count(*), bit_count(bitstring_agg(idx,1,5000)),
               count(*) FILTER (idx IS NOT NULL AND session >= ? AND
                                close_price>0 AND adjusted_close>0 AND volume>0),
               count(*) FILTER (idx IS NULL OR NOT coalesce(
                   p.close_price>0 AND p.adjusted_close>0 AND p.volume>0,false))
        FROM prices p JOIN receipts r USING(id) LEFT JOIN calendar USING(session)
        WHERE r.market='US' AND r.kind='eod' AND p.session BETWEEN ? AND ?
              AND r.code IN (SELECT unnest(?::VARCHAR[]))
        GROUP BY r.code
    """,[days,days,entry,days[0],days[-1],list(codes)]).fetchall()
    seen = {code:(rows, unique or 0, observed, bad) for code,rows,unique,observed,bad in bars}
    result = {k: Counter() for k in ("active","delisted")}
    for code,(pop, basic) in codes.items():
        counts = result[pop]
        rows, unique, observed, bad = seen.get(code,(0,0,0,0))
        counts["observed_in_period"] += int(observed>0)
        if not rows:
            counts["no_rows"] += 1
        elif unique != len(days):
            counts["incomplete_calendar"] += 1
        elif rows != len(days) or bad:
            counts["extra_or_invalid"] += 1
        else:
            counts["complete_bars"] += 1
            counts["basic_candidates"] += int(basic)
    return dict(first=days[0], entry=entry, last=days[-1], sessions=len(days), populations=result)


def _evidence(db):
    """Distinguish calendar dates from evidence of a dated investable universe."""
    receipts = dict(db.execute("""
        SELECT kind, count(*) FROM receipts WHERE market='US' GROUP BY kind
    """).fetchall())
    distributions = {}
    for pop, total, dated, later, earlier in db.execute("""
        WITH stocks AS (
            SELECT code, min(population) AS pop FROM listings WHERE market='US'
            GROUP BY code HAVING count(*)=1 AND bool_and(asset_class='Common Stock' AND addressable)
        )
        SELECT pop, count(*), count(try_cast(payable AS DATE)),
               count(*) FILTER (try_cast(payable AS DATE)>ex_date),
               count(*) FILTER (try_cast(payable AS DATE)<ex_date)
        FROM distributions d JOIN receipts r USING(id) JOIN stocks USING(code)
        WHERE market='US' AND kind='div' GROUP BY pop
    """).fetchall():
        distributions[pop] = dict(total=total, deferred=later, missing_or_invalid=total-dated,
                                  before_ex_date=earlier)
    return dict(receipt_types=receipts, distributions=distributions,
                unverified=["dated_primary_identity", "historical_membership",
                            "terminal_proceeds", "cash_availability"])


def audit(source):
    with archive_matrix._snapshot(source) as view:
        report = world_quality.read_snapshot(view["quality"])["report"]
        require(report["report_version"] == world_quality.VERSION and
                report["research_authorized"] is False, "Unsupported quality report")
        with duckdb.connect(str(view["database"]),read_only=True,config=clean.CONFIG) as db:
            db.begin()
            cp = dates.verified_checkpoint(db,report)
            lineage,_ = world_quality.receipt_lineage(db,through=cp["responses"])
            require(lineage == report["checkpoint"]["receipt_lineage_sha256"], "Changed lineage")
            cp["receipt_lineage_sha256"] = lineage
            populations,codes = _inventory(db)
            windows = {}
            for n in (1,5,10,15):
                window = dict(start_year=2026-n,end_year=2025)
                windows[str(n)] = _window(db,rotation_dates.sessions(window),codes,
                                          rotation_dates.entry(window))
            return dict(checkpoint=cp,populations=populations,windows=windows,evidence=_evidence(db),
                        research_authorized=False, state="INVENTORY_ONLY")


if __name__ == "__main__":
    print(json.dumps(audit(dict(database=dates.DEFAULT_DATABASE, quality=dates.DEFAULT_QUALITY)),
                     sort_keys=True,indent=2))
