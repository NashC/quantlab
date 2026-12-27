"""Replay cash-only holding paths with dated distribution receipts, never trading on a repair."""
import json
import sys
from collections import Counter,defaultdict
from decimal import Decimal as D
from pathlib import Path

import duckdb
from quantlab.gold_endpoint_accounts import bind_actions,check_inputs
from quantlab.gold_us_actions import inventory
from quantlab.gold_monthly_coverage import build_paths
from quantlab.gold_repair_impact import blockers,load
from quantlab.gold_lab import checked
from quantlab.gold_reviewed import PARENT,TAPE
from quantlab.gold_distribution_grid import EVENTS,marks
from quantlab.historian import require


def reason(row):
    count,kind,amount,wrong,receipt,prev,close,adjprev,adj,prior,raw_ret,unmatched=row
    if count!=1 or kind!="cash" or wrong is not False or not receipt:
        return "action identity"
    if not prev or prior!=prev or unmatched is not False:
        return "prior or listing"
    if not all(x and D(str(x)).is_finite() and x>0 for x in (amount,prev,close,adjprev,adj)) or amount>=prev:
        return "terms"
    cash,p,q,l,r=map(lambda v:D(str(v)),(amount,prev,close,adjprev,adj))
    if raw_ret is None or not D(str(raw_ret)).is_finite() or abs((q+cash)/p-1-D(str(raw_ret)))>=D("1e-10"):
        return "cash return"
    if abs(r/l-q/(p-cash))>D("0.0001"):
        return "adjustment"
    return "matched"


def run(root,history,wide,out,*,international=False):
    meta=load(root/"execution.json",PARENT)
    checked(root/"gold.parquet",meta["signals"])
    events=wide.parent/"bulk-reviewed/events.csv"
    saved=wide.parent.parent/"cash-reconciliation/sensitivity.parquet"
    checked(events,EVENTS)
    checked(saved,TAPE)
    report={}
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        db.read_csv(str(events),header=True).create_view("events")
        db.read_parquet(str(saved)).create_view("saved")
        folders=check_inputs(db,history)
        if not international:
            inventory(db,history,meta["markets"]["US"]["days"])
        markets=sorted(set(folders)-{"TO"}) if international else ("US","TO")
        for m in markets:
            scope=meta["markets"][m]
            days=scope["days"]
            checked(root/f"{m}.parquet",scope["sha256"])
            db.read_parquet(str(root/f"{m}.parquet")).create_view("tape",replace=True)
            build_paths(db,m,scope)
            folder=folders.get(m,history/"breadth-v14")
            _,only=blockers(db,folder)
            bind_actions(db,m,folder)
            evidence=marks(db,m,days)
            db.execute("create or replace temp table dates as select ordinality-1 i,d::date day_ from unnest(?) with ordinality u(d)",[days])
            checks=db.execute("""with actions as (
                select id,ex_date,sum(events) n,min(kind) kind,min(amount) amount,bool_or(wrong_unit) wrong,
                       min(receipt) receipt from a group by id,ex_date),
                unique_raw as (from raw qualify count(*) over(partition by id,i)=1)
                select g.id,g.k,g.i,u.stop,a.n,a.kind,a.amount,a.wrong,a.receipt,p.px,b.px,p.adj,b.adj,
                       t.px,b.ret,b.unmatched
                from gaps g join universe u using(id,k) join dates d using(i)
                left join actions a on a.id=g.id and a.ex_date=d.day_
                left join unique_raw b on b.id=g.id and b.i=g.i
                left join unique_raw p on p.id=g.id and p.i=g.i-1
                left join tape t on t.id=g.id and t.i=g.i-1 order by g.id,g.k,g.i""").fetchall()
            tape={(key,i):r for key,i,r in db.sql("select id,i,ret from tape semi join gaps using(id)").fetchall()}
            paths=defaultdict(list)
            for k,start,i,stop,*fields in checks:
                if (k,start) not in only:
                    continue
                why=reason(fields)
                level=next((l for l in ("issuer","archive") if (k,i) in evidence[l]),None)
                if level and why=="matched":
                    require(abs(evidence[level][k,i]-fields[-2])<1e-10,"Overlay disagreement")
                paths[k,start,stop].append((i,level,why,fields[4]))
            require(len(paths)==len(only),"Lost holding periods")
            results=[]
            for (k,start,stop),items in paths.items():
                missing={why if why!="matched" else "no approved overlay"
                         for i,l,why,_ in items if not l or why!="matched"}
                level="review" if missing else "issuer" if all(l=="issuer" for _,l,_,_ in items) else "archive"
                nav=None
                if not missing:
                    require(len({i for i,*_ in items})==len(items) and
                            all(start<i<stop and (k,i) not in tape for i,*_ in items),
                            "Duplicate payment or overlapping execution mark")
                    require((k,start) in tape and (k,stop) in tape,"Trading boundary")
                    wealth=D(1)
                    for i in range(start+1,stop+1):
                        r=tape.get((k,i),evidence[level].get((k,i)))
                        require(r is not None and r>-1,"Missing return")
                        wealth*=1+D(str(r))
                    nav=float(wealth)
                results.append(dict(id=k,start=days[start],stop=days[stop],level=level,wealth=nav,
                    reasons=sorted(missing),payments=[[days[i],l,why,ref] for i,l,why,ref in items]))
            report[m]=results
            print(m,Counter(r["level"] for r in results),Counter(x for r in results for x in r["reasons"]))
    with out.open("x") as stream:
        json.dump(dict(source=PARENT,paths=report,promotions=0),stream,allow_nan=False)


if __name__=="__main__":
    require(len(sys.argv)==5 or (len(sys.argv)==6 and sys.argv[-1]=="--international"),
            "Expected ROOT HISTORY WIDE OUT [--international]")
    run(*map(Path,sys.argv[1:5]),international=len(sys.argv)==6)
