"""Single-venue, single-currency discovery sensitivity. Global grades stay fixed."""
import json
import sys
from pathlib import Path

import duckdb

from quantlab.gold_distribution_grid import EVENTS, REFERENCE, marks, replay
from quantlab.gold_holding_batch import raw_files
from quantlab.gold_return_repair import repair
from quantlab.gold_lab import checked
from quantlab.gold_reviewed import PARENT, TAPE
from quantlab.historian import require


def select_scope(db, local):
    # A listing must be unique within this exact venue and quote unit as of the fill.
    # Never choose the best performing line or count duplicate lines within the pool.
    if local:
        db.execute("""create or replace temp view gold as
            select * exclude(isin_lines), case when length(isin)=12 then
              count(*) over (partition by market,currency,isin,fill) end as isin_lines
            from original""")
    else:
        db.execute("create or replace temp view gold as from original")


def build(root, events, tape, reference, history, market, out):
    require(market in ("SW","LSE"), "Unsupported venue")
    for path,expected in [(root/"execution.json",PARENT),(events,EVENTS),
                          (tape,TAPE),(reference,REFERENCE)]:
        checked(path,expected)
    meta = json.loads((root/"execution.json").read_bytes())
    scope = meta["markets"][market]
    checked(root/"gold.parquet",meta["signals"])
    checked(root/(market+".parquet"),scope["sha256"])
    trials = json.loads(reference.read_bytes())["trials"]
    template = trials[0]["plan"]
    report = dict(release=PARENT,market=market,promotions=0)
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("original")
        db.read_csv(str(events),header=True).create_view("events")
        db.read_parquet(str(tape)).create_view("saved")
        overlays = marks(db,market,scope["days"])
        select_scope(db,False)
        raw_files(db,history)
        fixes = repair(db,root,history,market,scope)
        require(not fixes.keys() & overlays["archive"].keys(), "Dividend overlap")
        overlays["price_test"] = overlays["archive"] | fixes
        report["reconstructed"] = [[k,i,r] for (k,i),r in fixes.items()]
        for name in ("global","local"):
            select_scope(db,name=="local")
            months, listings = db.execute("""select count(*),count(distinct id) from gold
                where market=? and isin_lines=1 and cash_flag=''""",[market]).fetchone()
            rows = []
            for asset,currency,start,stop,_ in scope["choices"]:
                for year in range(max(2011,start),min(stop,2020)+1):
                    p = dict(template,market=market,asset=asset,currency=currency,start=year,end=year)
                    row = replay(db,root,meta,p,overlays,None,
                                 labels=("strict","issuer","archive","estimated_exit","price_test"))
                    rows.append(row)
            stats = dict(months=months,listings=listings,requests=len(rows),
                         sufficient=sum(min(r["eligible"].values())>=3 for r in rows),
                         strict_prices=sum(not any(r["scenarios"]["strict"]["reasons"]) for r in rows),
                         price_test=sum(not any(r["scenarios"]["price_test"]["reasons"]) for r in rows),
                         cash_sensitivity=sum(not any(r["scenarios"]["archive"]["reasons"]) for r in rows))
            print(market,name,stats)
            report[name] = dict(stats=stats,runs=rows)
        raw_files(db,history)
    for old,new in zip(report["global"]["runs"],report["local"]["runs"],strict=True):
        require(old["plan"]==new["plan"] and all(new["eligible"][k]>=v for k,v in old["eligible"].items()),
                "Lost an existing listing")
    report["changes"] = {}
    for label in ("strict","archive","price_test"):
        def complete(scope):
            return {(r["plan"]["asset"], r["plan"]["currency"], r["plan"]["start"])
                    for r in report[scope]["runs"] if not any(r["scenarios"][label]["reasons"])}
        before, after = complete("global"), complete("local")
        report["changes"][label] = dict(gained=sorted(after-before),lost=sorted(before-after))
    with out.open("x") as stream:
        json.dump(report,stream,sort_keys=True,allow_nan=False)


if __name__=="__main__":
    build(*map(Path,sys.argv[1:6]),sys.argv[6],Path(sys.argv[7]))
