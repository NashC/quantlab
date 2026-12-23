"""One offline US panel per research session, backed by original Historian receipts."""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import date
import json
from statistics import median
from time import perf_counter

from quantlab import explore, pilot_projection as pilot, world_database as world
from quantlab.historian import require

# Verified Pi report, 2026-12-13 vintage. Existing stock pilots retain their original pin.
CURRENT = (398838, "931bb84a6ab4781f77ac1db8194ff1a3f3e498fe4cb8138a4eb69c767887239c")


@contextmanager
def session(codes, *, checkpoint=CURRENT):
    """Yield query(start, end) with inclusive ISO dates. No persistent derived copy."""
    codes = tuple(codes)
    with pilot.open_panel(codes, checkpoint=checkpoint) as db:
        require(not db.execute("SELECT 1 FROM rejects LIMIT 1").fetchone(),
                "Unassigned source rows in requested panel")
        listings = db.execute("""SELECT code, name, venue, currency, asset_class, isin, population, id
            FROM listings WHERE addressable AND code IN (SELECT unnest(?)) ORDER BY code,id,ordinal""",
                              [list(codes)]).fetchall()
        require(Counter(x[0] for x in listings) == Counter(codes), "Missing or ambiguous listing")
        receipts = db.execute("""SELECT job,id,sha256,source_rows,intake_state,issues
                                 FROM receipts ORDER BY job""").fetchall()
        def query(start, end):
            days = explore.sessions_for(date.fromisoformat(start), date.fromisoformat(end))
            args = [days[0], days[-1]]
            prices = db.execute(f"""SELECT code,session,close_price,adjusted_close,volume,id,ordinal
                FROM prices JOIN receipts USING(id) WHERE session BETWEEN ? AND ?
                AND ({world.ALL_ZERO_BAR}) IS NOT TRUE ORDER BY code,session,ordinal""", args).fetchall()
            dividends = db.execute("""SELECT code,ex_date,original_amount,currency,declared,recorded,
                payable,id,ordinal FROM distributions JOIN receipts USING(id)
                WHERE ex_date BETWEEN ? AND ? ORDER BY code,ex_date,ordinal""", args).fetchall()
            splits = db.execute("""SELECT code,ex_date,terms,id,ordinal FROM splits JOIN receipts USING(id)
                WHERE ex_date BETWEEN ? AND ? ORDER BY code,ex_date,ordinal""", args).fetchall()
            return dict(checkpoint=checkpoint, sessions=days, listings=list(listings), receipts=list(receipts),
                        prices=prices, dividends=dividends, splits=splits, research_authorized=False)
        yield query


def coverage(data):
    """Require opening and all subsequent closes per interval. Never infer execution."""
    dates = data["sessions"]
    months = {}
    for i in range(1,len(dates)):
        months.setdefault(dates[i][:7],set()).update((dates[i-1],dates[i]))
    result = {}
    counts = Counter((code,day) for code,day,*_ in data["prices"])
    good, liquid = defaultdict(set), defaultdict(set)
    for code,day,close,adj,volume,*_ in data["prices"]:
        if counts[code,day] == 1 and close > 0 and adj > 0:
            good[code].add(day.isoformat())
            if volume > 0:
                liquid[code].add(day.isoformat())
    expected = set(dates)
    for code,_,_,currency,asset,isin,_,_ in data["listings"]:
        result[code] = dict(asset=asset,currency=currency,isin=isin,
            missing_or_invalid=len(expected-good[code]),
            extra_dates=len(good[code]-expected),
            covered_periods=sum(window <= good[code] for window in months.values()),
            positive_volume_periods=sum(window <= liquid[code] for window in months.values()))
    return result


def basket(codes, start, end, *, batch_size=100, checkpoint=CURRENT):
    """Read large mixed US lists in bounded panels. Return only a complete summary."""
    codes = tuple(codes)
    require(type(batch_size) is int and 1 <= batch_size <= 100, "Invalid panel size")
    require(codes and len(codes) == len(set(codes)), "Empty or duplicate basket")
    result, receipts = {}, []
    for i in range(0, len(codes), batch_size):
        group = codes[i:i+batch_size]
        with session(group, checkpoint=checkpoint) as query:
            data = query(start, end)
            summary = coverage(data)
            require(summary.keys() == set(group) and data["checkpoint"] == checkpoint,
                    "Incomplete or inconsistent panel")
            result.update(summary)
            receipts.extend(row[:3] for row in data["receipts"] if row[0].split()[0] in
                            ("eod", "div", "splits"))
            del data
    expected = {f"{kind} US {code}" for code in codes for kind in ("eod", "div", "splits")}
    require(len(receipts) == len(expected) and {row[0] for row in receipts} == expected,
            "Missing or duplicated source evidence")
    return dict(checkpoint=checkpoint, start=start, end=end, coverage=result,
                receipts=sorted(receipts), research_authorized=False)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("codes",nargs="+")
    parser.add_argument("--start",default="2023-12-29")
    parser.add_argument("--end",default="2025-12-31")
    parser.add_argument("--basket",action="store_true",help="Summarize mixed US panels in groups of 100")
    args=parser.parse_args()
    if args.basket:
        print(json.dumps(basket(args.codes,args.start,args.end),indent=2))
        return
    start=perf_counter()
    with session(args.codes) as query:
        data=query(args.start,args.end)
        first=perf_counter()-start
        times=[]
        for _ in range(5):
            t=perf_counter()
            repeat=query(args.start,args.end)
            times.append(perf_counter()-t)
            require(repeat==data,"Different repeat result")
    print(json.dumps(dict(first_seconds=first,repeat_median_seconds=median(times),
        checkpoint=data["checkpoint"],counts={k:len(data[k]) for k in
        ("sessions","prices","dividends","splits","listings")},coverage=coverage(data),
        research_authorized=False),indent=2))


if __name__=="__main__":
    main()
