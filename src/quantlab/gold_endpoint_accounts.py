"""Quarterly discovery accounts. Observed prices authorize no new trades or daily marks."""
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
import json
from math import isfinite, prod
from pathlib import Path
import sys

import duckdb

from quantlab.gold_endpoint_review import LIMITS, review, screen
from quantlab.gold_distribution_grid import EVENTS, marks
from quantlab.gold_holding_batch import raw_files
from quantlab.gold_lab import checked, fingerprint, schedule, targets, validate
from quantlab.gold_return_repair import repair
from quantlab.gold_reviewed import PARENT, TAPE
from quantlab.historian import require

CONTROL = "36cf8d6c5a67831c0100fc710feb9015f2c5572c85c3c3b8ff35e3d1ef55707b"
ACTIONS = "d5829e97f14e16e1a83e7527141bd98949185e01d53263ea0dfe57fa949d9cb9"
LEVELS = ("strict", "archive", "regional", "endpoint")


def check_inputs(db, history):
    raw_files(db, history)
    folders = {m:history/f"breadth-v{v}"/m for m,v in
               db.sql("select distinct market,vintage from gold where market!='US'").fetchall()}
    hashes = {m:fingerprint(p/"all_actions.parquet") for m,p in folders.items()}
    require(sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()==ACTIONS,
            "Changed action inventory")
    return folders


def bind_actions(db, market, folder):
    # Keep one view namespace. A TEMP view otherwise shadows the next market.
    if market == "US":
        db.execute("create or replace view a as from us_events")
    else:
        db.read_parquet(str(folder/"all_actions.parquet")).create_view("a",replace=True)


def holding(key, start, stop, days, tape, cash, fixes, actions, adjusted):
    bars = tape[key]
    if start not in bars or stop not in bars:
        return "execution", None
    missing = [(key,i) for i in range(start+1,stop) if i not in bars]
    if all(pair in cash or pair in fixes for pair in missing):
        route = "strict" if not missing else "archive" if all(p in cash for p in missing) else "regional"
        factor = prod(1+(bars[i][0] if i in bars else
                         cash.get((key,i),fixes.get((key,i))))
                      for i in range(start+1,stop+1))
    else:
        if actions is None:
            return "inventory unavailable", None
        if any(d is None or days[start]<d<=days[stop] for d in actions.get(key,())):
            return "action review", None
        factor = bars[stop][1]/bars[start][1]
        left, right = adjusted.get((key,start)), adjusted.get((key,stop))
        if not left or not right or not isfinite(right/left) or abs(right/left-factor)>0.0001:
            return "basis review", None
        route = "endpoint"
    require(factor>0 and isfinite(factor),"Invalid holding multiple")
    return route, factor


def rebalance(held, value, keys, rate):
    require(len(keys)==len(set(keys))>0 and 0<=rate<=.01, "Invalid allocation")
    # Solve the self-financing equation with a monotone search.
    lo,hi = 0.,value
    for _ in range(55):
        mid = (hi+lo)/2
        target = mid/len(keys)
        volume = sum(abs(held.get(k,0)-(target if k in keys else 0))
                     for k in sorted(set(keys)|held.keys()))
        if mid+volume*rate>value:
            hi=mid
        else:
            lo=mid
    require(abs(mid+volume*rate-value)<1e-11 and mid>0,"Invalid rebalance")
    return target,volume,volume*rate


def account(orders, periods, level, bp, count):
    held = {}
    value = peak = 1.
    fees = turnover = dd = 0.
    path = []
    for start,stop in periods:
        basket = orders[start]
        if len(basket)!=count:
            return dict(block="coverage",at=start)
        for route,_ in basket.values():
            if route not in LEVELS[:LEVELS.index(level)+1]:
                return dict(block=route,at=start)
        target,volume,cost = rebalance(held,value,list(basket),bp/10000)
        if held:
            turnover += volume/value/2
        fees += cost
        held = {key:target*multiple for key,(_,multiple) in basket.items()}
        gross = sum(held.values())
        path.append(dict(start=start,end=stop,net_return=gross/value-1,nav=gross,cost=cost,
                         holdings=[[key,*basket[key]] for key in basket]))
        value = gross
        peak = max(peak,value)
        dd = max(dd,1-value/peak)
    years = (date.fromisoformat(periods[-1][1])-date.fromisoformat(periods[0][0])).days/365.25
    return dict(nav=value,fees=fees,turnover=turnover/years,quarter_end_drawdown=dd,path=path)


def evaluate(db, meta, trial, inputs, cache, inventory):
    p = trial["plan"]
    days = validate(p,meta)["days"]
    fills,end = schedule(days,p)
    books = targets(db,p,days,fills)
    periods = [(days[i],days[j]) for i,j in zip(fills,fills[1:]+[end],strict=True)]
    results = {level:[] for level in LEVELS}
    details = []
    for pos,book in enumerate(books.values()):
        flags = []
        orders = {}
        for i,j in zip(fills,fills[1:]+[end],strict=True):
            orders[days[i]] = {}
            for key,_,_ in book[i]:
                if (key,i,j) not in cache:
                    cache[key,i,j] = holding(key,i,j,days,*inputs)
                route, factor = cache[key,i,j]
                orders[days[i]][key] = route,factor
                reasons = screen(key,i,j,days,route,factor,*inputs[:3],inventory,inputs[-1])
                if reasons:
                    flags.append(dict(id=key,start=days[i],end=days[j],flags=reasons))
        details.append(flags)
        for level in LEVELS:
            actual = account(orders,periods,level,p["bp"],p["count"])
            if "scenarios" in trial and level in ("strict","archive"):
                old = trial["scenarios"][level]["accounts"][pos]
                require((old is None)==("block" in actual),"Completion drift")
                if old:
                    require(all(abs(old[k]-actual[k])<1e-9 for k in ("nav","turnover","fees")),
                            "Daily and quarterly accounts disagree")
            review(actual,flags)
            results[level].append(actual)
    return dict(plan=p,scenarios=results,flags=details)


def build(root, history, events, saved, control, out, *, include_us=False):
    for path,digest in ((root/"execution.json",PARENT),(events,EVENTS),(saved,TAPE),(control,CONTROL)):
        checked(path,digest)
    meta = json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    grid = json.loads(control.read_bytes())
    trials = grid["prior_years"]+grid["comparisons"]
    def identity(plan):
        return tuple(plan[k] for k in ("market","asset","currency","start"))
    fixed = {identity(t["plan"]) for t in trials}
    for m,scope in meta["markets"].items():
        for asset,unit,start,end,_ in scope["choices"]:
            for year in range(max(start,2011),min(end,2020)+1):
                plan = dict(trials[0]["plan"],market=m,asset=asset,currency=unit,start=year,end=year)
                if identity(plan) not in fixed:
                    trials.append(dict(plan=plan))
    results = []
    counts = Counter()
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        db.read_csv(str(events),header=True).create_view("events")
        db.read_parquet(str(saved)).create_view("saved")
        folders = check_inputs(db,history)
        if include_us:
            from quantlab.gold_us_actions import inventory as check_us
            us_summary=check_us(db,history,meta["markets"]["US"]["days"])
        for market,scope in sorted(meta["markets"].items()):
            checked(root/f"{market}.parquet",scope["sha256"])
            plans = [t for t in trials if t["plan"]["market"]==market]
            ids = set()
            for trial in plans:
                p = trial["plan"]
                days = scope["days"]
                fills,_ = schedule(days,p)
                book = targets(db,p,days,fills)
                ids.update(k for rows in book.values() for group in rows.values() for k,_,_ in group)
            db.execute("create or replace temp table selected as select unnest(?)::bigint id",[sorted(ids)])
            db.read_parquet(str(root/f"{market}.parquet")).create_view("t",replace=True)
            tape = defaultdict(dict)
            for key,i,r,px in db.sql("select id,i,ret,px from t semi join selected using(id)").fetchall():
                require(i not in tape[key],"Duplicate quote")
                tape[key][i] = r,px
            inventory = None
            actions,adjusted = None,{}
            if market in folders or (market=="US" and include_us):
                folder = folders.get(market,history/"breadth-v14")
                bind_actions(db,market,folder)
                db.read_parquet(str(folder/"bars-*.parquet"),union_by_name=True).create_view("b",replace=True)
                actions = defaultdict(list)
                inventory = defaultdict(list)
                for key,day,kind,n,amount,wrong in db.sql("""select id,cast(ex_date as date),kind,events,
                        amount,wrong_unit from a semi join selected using(id)""").fetchall():
                    day = str(day) if day else None
                    actions[key].append(day)
                    inventory[key].append((day,kind,n,amount,wrong))
                for key,i,px,adj in db.sql("""select id,i,px,adj from b semi join selected using(id)
                    qualify count(*) over(partition by id,i)=1""").fetchall():
                    if i in tape[key] and px==tape[key][i][1] and adj and adj>0 and isfinite(adj):
                        adjusted[key,i] = adj
            cash = marks(db,market,scope["days"])["archive"]
            fixes = repair(db,root,history,market,scope) if market in ("SW","LSE") else {}
            cache = {}
            for trial in plans:
                results.append(evaluate(db,meta,trial,(tape,cash,fixes,actions,adjusted),cache,inventory))
            counts.update(route for route,_ in cache.values())
        check_inputs(db,history)
    original = [t for t in results if identity(t["plan"]) in fixed]
    require(len(original)==254 and len({identity(t["plan"]) for t in results})==len(trials) and len({t["plan"]["market"] for t in results})==25,"Incomplete grid")
    summary = {level:sum(all("nav" in x for x in t["scenarios"][level]) for t in results)
               for level in LEVELS}
    controls = {level:sum(all("nav" in x for x in t["scenarios"][level]) for t in original)
               for level in LEVELS}
    print("Fixed requests",controls,"All requests",len(results))
    screened = {level:sum(all(a["status"]=="screened" for a in r["scenarios"][level])
                          for r in results) for level in LEVELS}
    print("Screened",screened)
    report = dict(screened=screened,limits=LIMITS,fixed_pairs=controls,requests=len(results),release=PARENT,control=CONTROL,action_inventory=ACTIONS,markets=25,
                  fallback_unavailable=["US"],promotions=0,intervals=dict(counts),
                  pairs=summary,comparisons=results)
    if include_us:
        report.update(us_inventory=us_summary,fallback_unavailable=[])
    with out.open("x") as stream:
        json.dump(report,stream,sort_keys=True,allow_nan=False)
    print(counts,summary)


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths",type=Path,nargs=6)
    parser.add_argument("--include-us",action="store_true")
    args=parser.parse_args()
    build(*args.paths,include_us=args.include_us)
