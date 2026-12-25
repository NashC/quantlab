"""Offline classification of missing or untraded first blockers."""
import csv
import json
from pathlib import Path
import sys

import duckdb

from quantlab.gold_lab import checked, fingerprint
from quantlab.gold_universe import PANELS


def gap_type(reason, active, previous, following, price):
    if not active:
        return "no panel trades"
    if reason == "absent":
        return "isolated gap" if previous and following else "extended gap"
    if not previous or not following:
        return "thin or suspended"
    return "unchanged quote" if price == previous else "changed without volume"


def review(history, package, baseline, out):
    out.mkdir(mode=0o700, exist_ok=True)
    stamp = fingerprint(package/"execution.json")
    meta = json.loads((package/"execution.json").read_text())
    versions = {m:v for v,names in PANELS.items() for m in names.split()} | {"US":14}
    with baseline.open() as f:
        trials = list(csv.DictReader(f))
    if {r["snapshot"] for r in trials} != {stamp}:
        raise ValueError("Wrong strict scan")
    with duckdb.connect(config={"threads":2,"memory_limit":"1300MB"}) as db, (
            out/"price_review.csv").open("w") as f:
        writer = csv.writer(f)
        writer.writerow("market id code day reason hits trading_lines prior close next classification canonical_close".split())
        db.read_parquet(str(history/"canonical-v3/daily-*.parquet")).create_view("canonical")
        db.read_parquet(str(history/"canonical-v3/feeds.parquet")).create_view("feeds")
        db.execute("""create temp table alternate as select id,market,code,session,close_price
            from canonical join feeds using(id) semi join
            (select distinct market,code,day from read_csv_auto(?) where status='mark') t
            on t.market=feeds.market and t.code=feeds.code and t.day=session
            where not recovered qualify count(*) over(partition by id,market,code,session)=1""",[str(baseline)])
        for market, scope in meta["markets"].items():
            checked(package/(market+".parquet"),scope["sha256"])
            folder = history/f"breadth-v{versions[market]}"
            if market != "US":
                folder /= market
            days = scope["days"]
            if max(days)>"2020-12-31":
                raise ValueError("Outside discovery")
            rows = [(int(r["id"]),days.index(r["day"]),r["code"],r["day"]) for r in trials
                    if r["market"]==market and r["status"]=="mark"]
            if not rows:
                continue
            db.execute("create or replace temp table need(id bigint,i integer,code varchar,day date)")
            db.executemany("insert into need values (?,?,?,?)",rows)
            db.read_parquet(str(folder/"bars-*.parquet"),union_by_name=True).create_view("bars",replace=True)
            results = db.execute("""with requests as (select id,i,code,day,count(*) hits from need group by all),
              nearby as (select id,i,px,volume,volume>0 and px>0 and isfinite(px*volume) and not recovered as traded
                  from bars where i in (select i+delta from need cross join range(-1,2) d(delta))),
              active as (select i,count(distinct id) n from nearby where traded group by i)
              select r.id,r.code,r.day,case when b.id is null then 'absent'
                when b.volume=0 then 'zero volume' else 'other' end,
                r.hits,coalesce(n,0),a.px,b.px,c.px,v.close_price
              from requests r left join nearby b on b.id=r.id and b.i=r.i
              left join nearby a on a.id=r.id and a.i=r.i-1 and a.traded
              left join nearby c on c.id=r.id and c.i=r.i+1 and c.traded
              left join active on active.i=r.i
              left join alternate v on v.id=r.id and v.market=? and v.code=r.code and v.session=r.day
              order by r.id,r.i""",[market]).fetchall()
            if len(results)!=len(set(rows)):
                raise ValueError("Ambiguous listing")
            for key,code,day,reason,hits,n,prior,px,nxt,other in results:
                if reason!="other":
                    writer.writerow([market,key,code,day,reason,hits,n,prior,px,nxt,
                                     gap_type(reason,n,prior,nxt,px),other])
            f.flush()


if __name__=="__main__":
    review(*map(Path,sys.argv[1:]))
