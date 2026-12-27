"""Four frozen international holding-gap cohorts. No daily marks or new trades."""
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import sys

import duckdb

from quantlab.gold_endpoint_accounts import ACTIONS
from quantlab.gold_lab import checked,fingerprint
from quantlab.gold_silver import international,international_counts,international_inputs,PARENT,WORLD_RELEASE
from quantlab.historian import require
from quantlab.silver_intervals import simulate
from quantlab.world_blockers import GRID

VOLUME="volume sequence"
COHORTS={"SW":({"absent"},45),"XETRA":({"absent",VOLUME},42),
         "LSE":({VOLUME},38),"KO":({VOLUME},32)}
COVERAGE="768bb5b8662f480225abc1e8c30aa816fbeae2f7d0c2542b7950002e744fe339"


def cohort(records,market):
    needed,count=COHORTS[market]
    chosen=[r["index"] for r in records if r["status"]=="blocked"
            and {reason for leg in r["legs"] for reason,_,_ in leg}==needed]
    require(len(chosen)==len(set(chosen))==count,"Unexpected market cohort")
    return chosen


def check_intervals(result,record,days):
    expected={(k,i) for leg in record["legs"] for _,k,i in leg}
    actual=set()
    positions={d:i for i,d in enumerate(days)}
    for k,a,b,route,multiple in result["intervals"]:
        lo,hi=positions[a],positions[b]
        require(hi-lo>=2 and hi+1<len(days) and route in {"flat","missing","compound"}
                and .8<multiple<1.2,"Invalid recovered interval")
        for i in range(lo+1,hi+1):
            require((k,i) not in actual,"Overlapping intervals")
            actual.add((k,i))
    require(actual==expected,"Recovered sessions differ from the frozen gaps")


def eligible(rows):
    return [r["index"] for r in rows if r["status"]=="blocked"
            and {why for leg in r["legs"] for why,_,_ in leg} in
            ({"absent"},{VOLUME},{"absent",VOLUME})]


def investigate(root,wide,folder,scope,market,rows,records,expanded=False,resolver=None):
    days=scope["days"]
    checked(root/f"{market}.parquet",scope["sha256"])
    paths,_=international_inputs(wide,PARENT)
    marks=international(wide,PARENT,market,days)[0] if market in international_counts(paths) else {}
    selected=eligible(records) if expanded else cohort(records,market)
    if not selected:
        return dict(tested=0,complete=0,overlapping={},results=[],blocked=[])
    by_index={r["index"]:r for r in records}
    holdings=defaultdict(dict)
    bars=defaultdict(dict)
    actions=defaultdict(set)
    results=[]
    failures=[]
    counts=Counter()
    with duckdb.connect(config={"threads":1}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        db.read_parquet(str(root/f"{market}.parquet")).create_view("t")
        db.read_parquet(str(folder/"bars-*.parquet"),union_by_name=True).create_view("b")
        db.read_parquet(str(folder/"all_actions.parquet")).create_view("a")
        for k,i,px,r in db.sql("select id,i,px,ret from t").fetchall():
            require(i not in holdings[k] and (k,i) not in marks,"Overlapping price")
            holdings[k][i]=px,r
        # Only raw gap listings need anchor checks. Strict observations still cover every name.
        ids=sorted({k for rec in records if rec["index"] in selected
                    for leg in rec["legs"] for _,k,_ in leg})
        db.execute("create temp table wanted as select unnest(?) id",[ids])
        for k,i,*bar in db.sql("""select id,i,px,adj,status,volume,recovered,unmatched
                from b semi join wanted using(id)""").fetchall():
            require(i not in bars[k],"Duplicate bar")
            bars[k][i]=bar
        require(set(bars)==set(ids),"Missing raw listing history")
        for k,day in db.sql("select id,ex_date::date from a semi join wanted using(id)").fetchall():
            require(day is not None,"Undated action")
            actions[k].add(str(day))
        for idx in selected:
            p=rows[idx]["plan"]
            require(p["market"]==market and p["unique"] and not p["estimate"],"Unexpected selection")
            result=simulate(p,db,days,holdings,bars,actions,marks,counts,failures,compound=True,resolver=resolver)
            if result:
                check_intervals(result,by_index[idx],days)
                result["index"]=idx
                results.append(result)
            else:
                failures[-1]["index"]=idx
    require(len(results)+len(failures)==len(selected),"Missing comparison")
    causes=Counter()
    for item in failures:
        causes.update(sorted({x["reason"] for x in item["failures"]}))
    return dict(tested=len(selected),complete=len(results),overlapping=causes,
                results=results,blocked=failures)


def run(root,wide,history,out,*,expanded=False):
    checked(root/"execution.json",PARENT)
    meta=json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    checked(wide/"world74.json",GRID)
    checked(wide/"coverage77.json",COVERAGE)
    grid=json.loads((wide/"world74.json").read_bytes())
    coverage=json.loads((wide/"coverage77.json").read_bytes())
    require(coverage["source"]==GRID and grid["release"]==WORLD_RELEASE,"Release mismatch")
    with duckdb.connect() as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        folders={m:history/f"breadth-v{v}"/m for m,v in db.sql(
            "select distinct market,vintage from gold where market!='US'").fetchall()}
    hashes={m:fingerprint(f/"all_actions.parquet") for m,f in folders.items()}
    require(sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()==ACTIONS,
            "Corporate action inventory changed")
    hashes={str(f.relative_to(history)):fingerprint(f) for m,folder in folders.items()
            if m!="TO" for f in folder.glob("bars-*.parquet")}
    require(sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()==
            "ec516d3ae9d5736b3be9b4bf77ff28339242f69c1aee6125a0de23beddd5d261",
            "Frozen venue bars changed")
    venues=sorted(coverage["markets"]) if expanded else COHORTS
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures={m:pool.submit(investigate,root,wide,folders[m],meta["markets"][m],m,
                               grid["rows"],coverage["markets"][m]["records"],expanded) for m in venues}
        markets={m:f.result() for m,f in futures.items()}
    if expanded:
        require(sum(x["tested"] for x in markets.values())==498,"Changed international scope")
        print("International completions",sum(x["complete"] for x in markets.values()))
    for m,d in markets.items():
        print(m,d["tested"],d["complete"],d["overlapping"])
    with out.open("x") as stream:
        json.dump(dict(source=COVERAGE,release=WORLD_RELEASE,mode="global-intervals" if expanded else "interval-only",
                       promotions=0,markets=markets),stream,sort_keys=True,allow_nan=False)


if __name__=="__main__":
    require(len(sys.argv)==5 or (len(sys.argv)==6 and sys.argv[-1]=="--global"),"Invalid arguments")
    run(*map(Path,sys.argv[1:5]),expanded=len(sys.argv)==6)
