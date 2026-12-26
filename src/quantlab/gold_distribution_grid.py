"""Pinned research replay. Holding marks and exit estimates are separate scenarios."""
import json
import subprocess
import sys
from collections import Counter
from datetime import date
from statistics import stdev
from pathlib import Path

import duckdb

from quantlab.gold_completion_grid import JS
from quantlab.gold_holding_batch import raw_files
from quantlab.gold_lab import checked, leg, schedule, targets, _interval, validate
from quantlab.gold_reviewed import PARENT, TAPE
from quantlab.historian import require

EVENTS = "23da54874f6d83432d656a90a759801249cd095ded639c663ee9f2d12631a4a4"
REFERENCE = "9fea2c8cb9970d050d187b761029d9b228934d3a152e308bcaddb19b97837cec"


def marks(db, market, days):
    result = {"issuer":{}, "archive":{}}
    rows = db.execute("""select e.id,e.status,e.ex_date,s.i,s.ret,s.amount,s.px,s.prior_px
        from events e left join saved s on e.market=s.market and e.id=s.id and e.ex_date=s.ex_date
        where e.market=? and e.status in ('issuer','archive')""", [market]).fetchall()
    for key,status,date,i,ret,amount,px,prior in rows:
        require(i is not None and 0<i<len(days) and days[i]==str(date)
                and min(px,prior,amount)>0 and abs((px+amount)/prior-1-ret)<1e-10
                and (key,i) not in result["archive"], "Invalid or duplicate overlay")
        result["archive"][key,i] = ret
        if status=="issuer":
            result["issuer"][key,i] = ret
    return result


def verify_account(days, item, account):
    """Independently solve the fee equation by bisection for the fixed equal-weight grid."""
    held = {}
    cash = fees = turnover = drawdown = 0.
    prior = peak = 1.
    changes = []
    exits = list(item.get("events", []))
    require(len(account["path"]) == len(days), "Incomplete account")
    for i,day in enumerate(days):
        for event in exits[:]:
            if event["day"] == day:
                key = str(event["id"])
                require(key in held and event["effective"] <= day and event["cash"] > 0
                        and key not in item["orders"].get(day, {}).get("ids", {}),
                        "Ineligible exit")
                cash += held.pop(key)*event["cash"]/event["price"]
                exits.remove(event)
        for key in held:
            held[key] *= 1 + item["values"][key][i]
        value = cash + sum(held.values()) if i else 1.0
        if day in item["orders"]:
            ids = item["orders"][day]["ids"]
            require(len(ids)==3, "Incomplete basket")
            low, high = 0., value
            for _ in range(50):
                mid = (low+high)/2
                traded = sum(abs(held.get(k,0) - (mid/3 if k in ids else 0))
                             for k in held.keys() | ids.keys())
                if mid + traded*0.0005 > value:
                    high = mid
                else:
                    low = mid
            fees += value - (low+high)/2
            if i:
                turnover += traded/value/2
            cash = 0.
            value = (low+high)/2
            held = {key:value/3 for key in ids}
        changes.append(value/prior-1)
        prior = value
        peak = max(peak, value)
        drawdown = max(drawdown, 1-value/peak)
        require(abs(value-account["path"][i]) < 1e-10, "Daily balance mismatch")

    require(not exits, "Unapplied cash event")
    if len(days)>1:
        years = (date.fromisoformat(days[-1])-date.fromisoformat(days[0])).days/365.25
        metrics = dict(nav=prior, fees=fees, drawdown=drawdown, turnover=turnover/years,
                       cagr=prior**(1/years)-1, volatility=stdev(changes)*252**.5)
        for field,expected in metrics.items():
            require(abs(account[field]-expected)<1e-9, f"Account mismatch: {field}")


def unresolved(db, book, fills, end, data, scope, marks):
    """Count all overlapping failures, including ones after the first blocked leg."""
    missing = set()
    counts = Counter()
    for start,stop in zip(fills,fills[1:]+[end],strict=True):
        keys = {k for rows in book.values() for k,_,_ in rows[start]}
        for k in keys:
            last = scope["last"].get(str(k))
            for i in range(start,stop+1):
                if i in data[k]:
                    continue
                if i==start:
                    counts["entry"] += 1
                elif last is not None and i>last:
                    counts["ended"] += 1
                    break
                elif i==stop:
                    counts["boundary"] += 1
                elif (k,i) not in marks:
                    missing.add((k,i))
    if missing:
        keys,indices = zip(*sorted(missing))
        rows = db.execute("""with wanted as (select unnest(?) id, unnest(?) i)
            select case when count(b.id)=0 then 'absent'
                        when count(b.id)>1 then 'duplicate'
                        when bool_or(b.recovered) then 'recovered'
                        when min(b.volume)<=0 then 'no volume'
                        else 'status '||coalesce(min(b.status)::varchar,'unknown') end
            from wanted w left join raw b using(id,i) group by w.id,w.i""",
            [list(keys),list(indices)]).fetchall()
        require(len(rows)==len(missing), "Unclassified holes")
        counts.update(r[0] for r in rows)
    return dict(counts)


def replay(db, root, meta, plan, overlays, baseline, *, labels=("strict","issuer","archive","estimated_exit")):
    scope = meta["markets"][plan["market"]]
    days = scope["days"]
    fills,end = schedule(days,plan)
    book = targets(db,plan,days,fills)
    ids = sorted({key for rows in book.values() for group in rows.values() for key,_,_ in group})
    data = _interval(db,root/(plan["market"]+".parquet"),scope["sha256"],ids,fills[0],end)
    counts = dict(db.sql("select k,count(*) from candidates group by k").fetchall())
    result = dict(plan=plan,eligible={days[k]:counts.get(k,0) for k in fills},scenarios={})
    if baseline is not None:
        result["archive_gaps"] = unresolved(db,book,fills,end,data,scope,overlays["archive"])
    for label in labels:
        # No substitution across an order boundary or at final valuation.
        supplement = {pair:r for pair,r in overlays.get(label,{}).items()
                      if fills[0]<pair[1]<end and pair[1] not in fills}
        p = dict(plan,estimate=(label=="estimated_exit" and plan["market"]=="US"
                                and plan["asset"]=="Common Stock"))
        validate(p,meta)
        legs = [leg(rows,metric,p,scope,fills,end,data,meta["estimates"],mark_returns=supplement)
                for metric,rows in book.items()]
        packet = dict(days=days[fills[0]:end+1],legs=legs)
        accounts = [None,None]
        if any("reason" not in item for item in legs):
            accounts = json.loads(subprocess.check_output(["node","-e",JS],
                cwd=Path(__file__).parent,input=json.dumps(packet,allow_nan=False).encode()))
        reasons = [item.get("blocker",{}).get("kind") for item in legs]
        require(all((a is None and why) or (not why and a and len(a["path"])==len(packet["days"]))
                    for a,why in zip(accounts,reasons,strict=True)), "Account mismatch")
        for item, account in zip(legs, accounts, strict=True):
            if account:
                verify_account(packet["days"],item,account)
        if label=="strict" and baseline:
            require(accounts==baseline["accounts"] and reasons==baseline["reasons"], "Baseline changed")
        result["scenarios"][label] = dict(accounts=accounts,reasons=reasons,
            marks=[len(item.get("used_marks",[])) for item in legs],
            exits=[len(item.get("events",[])) for item in legs])
    if baseline is not None:
        complete = min(result["eligible"].values())>=3 and not result["archive_gaps"]
        require(complete == (not any(result["scenarios"]["archive"]["reasons"])),
                "Coverage disagrees with account replay")
    return result


def build(root, events, tape, reference, history, out):
    for path,sha in [(root/"execution.json",PARENT),(events,EVENTS),(tape,TAPE),(reference,REFERENCE)]:
        checked(path,sha)
    meta = json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    trials = json.loads(reference.read_bytes())["trials"]
    answers = []
    earlier = []
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        db.read_csv(str(events),header=True).create_view("events")
        db.read_parquet(str(tape)).create_view("saved")
        raw_files(db,history)
        for market,scope in sorted(meta["markets"].items()):
            (version,), = db.execute("select distinct vintage from gold where market=?",[market]).fetchall()
            folder = history/f"breadth-v{version}"
            if market!="US":
                folder /= market
            db.read_parquet(str(folder/"bars-*.parquet"),union_by_name=True).create_view("raw",replace=True)
            checked(root/(market+".parquet"),scope["sha256"])
            overlays = marks(db,market,scope["days"])
            for trial in trials:
                p = trial["plan"]
                if p["market"] != market:
                    continue
                answers.append(replay(db,root,meta,p,overlays,trial))
                for year in range(2016,2020):
                    if any(a==p["asset"] and c==p["currency"] and start<=year<=stop
                           for a,c,start,stop,_ in scope["choices"]):
                        earlier.append(replay(db,root,meta,dict(p,start=year,end=year),overlays,None))
        raw_files(db,history)
    require(len(answers)==54, "Missing plans")
    totals = {}
    for label in answers[0]["scenarios"]:
        rows = [a["scenarios"][label] for a in answers]
        totals[label] = dict(pairs=sum(not any(r["reasons"]) for r in rows),
            legs=sum(r["reasons"].count(None) for r in rows),
            first_blocks=dict(Counter(b for r in rows for b in r["reasons"] if b)))
    annual = {}
    for year in range(2016,2021):
        plans = [a for a in earlier+answers if a["plan"]["start"]==year]
        annual[year] = dict(requests=len(plans), pairs={
            label:sum(not any(a["scenarios"][label]["reasons"]) for a in plans)
            for label in totals})
    with out.open("x") as f:
        json.dump(dict(release=PARENT, events=EVENTS, promotions=0, totals=totals,
                       annual=annual, comparisons=answers, prior_years=earlier),f,allow_nan=False,sort_keys=True)
    print(totals)


if __name__ == "__main__":
    build(*map(Path,sys.argv[1:]))
