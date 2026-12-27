"""Offline impact of repair candidates. Never issue market requests or replace strict prices."""
from collections import Counter,defaultdict
from math import prod, isfinite
import json
import sys
from pathlib import Path

import duckdb
from quantlab.gold_distribution_grid import EVENTS, marks
from quantlab.gold_endpoint_accounts import account, check_inputs, schedule, targets
from quantlab.gold_eligibility_queue import segment
from quantlab.gold_lab import checked
from quantlab.gold_monthly_coverage import build_paths
from quantlab.gold_reviewed import PARENT,TAPE
from quantlab.historian import require


def load(path,digest):
    checked(path,digest)
    return json.loads(path.read_bytes())


def bridges(days,tape,chains):
    overlay={}
    for row in chains["paths"]:
        if not row["candidate"]:
            continue
        pending={}
        valid=True
        for c in row["chains"]:
            start=days.index(c["start"])
            stop=days.index(c["end"])+1
            require(stop-start+1==len(c["moves"]) and stop>start and
                    (row["id"],start-1) in tape and all(isfinite(x) and x>-1 for x in c["moves"]),
                    "Invalid bridge interval")
            for i,r in enumerate(c["moves"][:-1],start):
                key=row["id"],i
                require(key not in tape and key not in overlay and key not in pending,"Overlapping bridge")
                pending[key]=r
            # The strict successor must already reflect the recovered close.
            next_day=(row["id"],days.index(c["end"])+1)
            require(next_day in tape,"Missing successor")
            if not isfinite(tape[next_day]) or abs(tape[next_day]-c["moves"][-1])>1e-4:
                valid=False
        if valid:
            overlay.update(pending)
    return overlay


def brazil(db,scope,plans,chains):
    days=scope["days"]
    tape={(k,i):r for k,i,r in db.sql("select id,i,ret from tape").fetchall()}
    overlay=bridges(days,tape,chains)
    stats=Counter()
    for row in plans["comparisons"]:
        p=row["plan"]
        if p["market"]!="SA":
            continue
        fills,end=schedule(days,p)
        periods=list(zip(fills,fills[1:]+[end],strict=True))
        books=targets(db,p,days,fills)
        stats["requests"]+=1
        for label,quotes in [("strict",tape),("pilot",tape|overlay)]:
            done=0
            for book,base in zip(books.values(),row["scenarios"]["strict"],strict=True):
                orders={}
                for i,j in periods:
                    basket=orders[days[i]]={}
                    for key,_,_ in book[i]:
                        if (key,i) not in tape or (key,j) not in tape or any(
                                (key,t) not in quotes for t in range(i+1,j)):
                            basket[key]=("gap",None)
                        else:
                            basket[key]=("strict",prod(1+quotes[key,t] for t in range(i+1,j+1)))
                result=account(orders,[(days[i],days[j]) for i,j in periods],"strict",p["bp"],p["count"])
                if label=="strict":
                    require(("nav" in base)==("nav" in result),"Baseline completion changed")
                if "nav" in base:
                    require(abs(result["nav"]-base["nav"])<1e-9,"Strict return changed")
                done+=int("nav" in result)
            stats[label+"_legs"]+=done
            stats[label+"_pairs"]+=int(done==2)
    stats["candidate_marks"]=len(overlay)
    return dict(stats)


def blockers(db,folder):
    db.read_parquet(str(folder/"bars-*.parquet"),union_by_name=True).create_view("raw",replace=True)
    rows=db.sql("""with codes as (
      select g.id,g.k,g.i,case when g.role!='holding' then g.role
       when count(r.id)=0 then 'absent' when count(r.id)>1 then 'duplicate'
       when bool_or(r.recovered) then 'recovered' when min(r.volume) is null or not isfinite(min(r.volume)) or min(r.volume)<=0 then 'no volume'
       when min(r.status)=10 then 'cash' else 'status '||coalesce(min(r.status)::varchar,'unknown') end cause
       from gaps g left join raw r using(id,i) group by g.id,g.k,g.i,g.role)
       select id,k,string_agg(distinct cause,' + ' order by cause) from codes group by id,k""").fetchall()
    return dict(sorted(Counter(r[2] for r in rows).items(),key=lambda x:(-x[1],x[0]))),{(k,start) for k,start,cause in rows if cause=="cash"}


def cash_support(db,market,days,only):
    supported=marks(db,market,days)
    paths=defaultdict(set)
    for k,start,i in db.sql("select id,k,i from gaps").fetchall():
        if (k,start) in only:
            paths[k,start].add((k,i))
    require(set(paths)==only,"Cash path mismatch")
    return {label:sum(gaps<=values.keys() for gaps in paths.values())
            for label,values in supported.items()}


def run(root,history,wide,out):
    meta=load(root/"execution.json",PARENT)
    checked(root/"gold.parquet",meta["signals"])
    chains=load(wide/"chains.json","c60eb45aea0eb12eb670e20147d251093543c32367a328e377592f68ee72ccfb")
    plans=load(wide/"corrected/resolved.json","69d0a741b943600b50dacf9ae04da1eb8f3b5f0d3c0bd89e536fe9e92c46350a")
    eligibility=load(wide/"eligibility.json","55c6967e0a7c6e96b2d946677e748541c4de123648e16757b7a16343a849b770")
    conventions=load(wide/"conventions.json","ae775ce1aa719f5cd3a338ca871249c1124cb3860688a7108e55090a6d9da7a1")
    events=wide.parent/"bulk-reviewed/events.csv"
    checked(events,EVENTS)
    saved=wide.parent.parent/"cash-reconciliation/sensitivity.parquet"
    checked(saved,TAPE)
    result={"promotions":0,"blockers":{},"cash_support":{}}
    requests={(r["feed"],r["date"]) for r in eligibility["requests"]}
    costs=Counter()
    owners=Counter()
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        folders=check_inputs(db,history)
        db.read_parquet(str(saved)).create_view("saved")
        db.read_csv(str(events),header=True).create_view("events")
        for m in ("US","TO","KO","KQ","SA"):
            scope=meta["markets"][m]
            checked(root/f"{m}.parquet",scope["sha256"])
            db.read_parquet(str(root/f"{m}.parquet")).create_view("tape",replace=True)
            build_paths(db,m,scope)
            expected=sum(r["eligible"]-r["complete"] for r in eligibility["groups"] if r["market"]==m)
            require(db.sql("select count(*) from paths where gaps>0").fetchone()[0]==expected,"Path drift")
            if m=="SA":
                result["brazil"]=brazil(db,scope,plans,chains)
            elif m in ("US","TO"):
                codes,only=blockers(db,folders.get(m,history/"breadth-v14"))
                require(sum(codes.values())==expected,"Missing causes")
                result["blockers"][m]=codes
                result["cash_support"][m]=cash_support(db,m,scope["days"],only)
            else:
                days=scope["days"]
                for key,k,asset,indices in db.sql("""select id,k,asset_class,list(i order by i)
                    from gaps join universe using(id,k) where currency='KRW'
                    group by id,k,asset_class having bool_and(role='holding')""").fetchall():
                    batch={(segment(m,asset),days[j]) for i in indices for j in (i-1,i,i+1) if j<len(days)}
                    require(batch<=requests,"Unqueued evidence")
                    costs[len(batch)]+=1
                    owners.update(batch)
        result["korea"]=dict(interior_paths=sum(costs.values()),unique_requests=len(owners),
            request_counts=dict(costs),priority=[[*k,v] for k,v in sorted(owners.items(),key=lambda x:(-x[1],x[0]))])
        evidence={}
        for case in conventions:
            for day in case["days"]:
                key=(case["market"],case["id"],day)
                (status,)=db.execute("select status from events where market=? and id=? and ex_date=?",
                                      list(key)).fetchall()
                require(status[0] in ("issuer","archive"),"Unexpected evidence")
                evidence[key]=status[0]
        result["cash"]=[[*key,status] for key,status in sorted(evidence.items())]
    with out.open("x") as f:
        json.dump(result,f,sort_keys=True,indent=2,allow_nan=False)
    print(result["cash_support"])
    print(result["brazil"],sum(costs.values()),len(owners),Counter(evidence.values()))
    for m,c in result["blockers"].items():
        print(m,list(c.items())[:6])


if __name__=="__main__":
    run(*map(Path,sys.argv[1:]))
