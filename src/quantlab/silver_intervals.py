"""Frozen US/TO interval experiment. No daily series or eligibility changes."""
from collections import Counter, defaultdict
from math import isfinite, isclose
from pathlib import Path
import json
import sys

import duckdb

from quantlab.gold_endpoint_accounts import account, bind_actions, check_inputs
from quantlab.gold_lab import checked, schedule, targets
from quantlab.gold_silver import supplemental, PARENT, RELEASE
from quantlab.gold_us_actions import inventory
from quantlab.historian import require

REPORT = "bff35923e4696a5a37179bda61007e3f40fb29074b4beb69e5cc675113ae3feb"
ROUTES = {"no volume", "status 2", "absent", "status 3"}


def bridge(a, b, bars, tape, events, days, *, compound=False):
    """From strict a through the first resumed trade at b. Require strict b+1."""
    if a<0 or b+1>=len(days) or b-a < 2 or a not in tape or b+1 not in tape:
        return "anchors", None
    if any(i in tape for i in range(a+1,b+1)):
        return "strict overlap", None
    if any(days[a] <= day <= days[b+1] for day in events):
        return "action", None
    rows = [bars.get(i) for i in range(a,b+2)]
    for row in rows:
        if row is None:
            continue
        px, adj, status, volume, recovered, unmatched = row
        if recovered is not False or unmatched is not False or not all(
                x is not None and isfinite(x) and x>0 for x in (px,adj)):
            return "invalid", None
        if volume is None or not isfinite(volume) or volume<0:
            return "volume", None
    left, trade, right = rows[0], rows[-2], rows[-1]
    if not all(x and x[3]>0 for x in (left,trade,right)):
        return "trade", None
    if left[0]!=tape[a][0] or right[0]!=tape[b+1][0]:
        return "basis", None
    holes = rows[1:-2]
    if all(x is None for x in holes) and trade[2]==3:
        route = "missing"
    elif trade[2]==2 and all(x and x[2]==2 and x[3]==0 for x in holes):
        if any(x[:2]!=left[:2] for x in holes):
            return "changed zero-volume mark", None
        route = "flat"
    elif compound and len(holes)>=3 and all(x and x[2]==2 for x in rows[1:-1]):
        # Repeated zero/trade sequences with no strict mark between them.
        previous = left
        stale = False
        for x in rows[1:-1]:
            if x[3]==0:
                if x[:2]!=previous[:2]:
                    return "changed zero-volume mark", None
                stale = True
            else:
                if not stale:
                    return "mixed", None
                ratio = x[0]/previous[0]
                if not .8<ratio<1.2 or abs(x[1]/previous[1]-ratio)>1e-4:
                    return "basis or extreme", None
                previous = x
                stale = False
        route = "compound"
    else:
        return "mixed", None
    for first,last in ((left,trade),(trade,right)):
        gross = last[0]/first[0]
        if not .8<gross<1.2 or abs(last[1]/first[1]-gross)>1e-4:
            return "basis or extreme", None
    if tape[b+1][1] is None or not isclose(1+tape[b+1][1],right[0]/trade[0],rel_tol=1e-8):
        return "successor", None
    return route, trade[0]/left[0]


def simulate(plan, db, days, tape, raw, events, cash, counts, issues=None, compound=False, resolver=None):
    fills,end = schedule(days,plan)
    spans = list(zip(fills,fills[1:]+[end],strict=True))
    periods = [(days[a],days[b]) for a,b in spans]
    legs, evidence = [], {}
    failures = []
    for rule,book in targets(db,plan,days,fills).items():
        orders = {}
        for start,stop in spans:
            require(len(book[start])==plan["count"],"Unexpected underfill")
            basket = orders[days[start]] = {}
            for key,_,_ in book[start]:
                prices = tape[key]
                require(start in prices and stop in prices,"Protected execution")
                require(len({k for k,_,_ in book[start]})==plan["count"],"Duplicate holding")
                require(prices[start][0] is not None and isfinite(prices[start][0])
                        and prices[start][0]>0,"Invalid entry")
                gross = 1.
                i = start+1
                while i<=stop:
                    if i in prices:
                        px,r = prices[i]
                        require(px is not None and isfinite(px) and px>0 and r is not None
                                and isfinite(r) and r>-1,"Invalid strict holding")
                        gross *= 1+r
                    elif (key,i) in cash:
                        gross *= 1+cash[key,i]
                    else:
                        a = i-1
                        while i+1<stop and i+1 not in prices and (key,i+1) not in cash:
                            i += 1
                        require(start<=a<i<stop and i+1<=stop,"Gap outside holding period")
                        route,factor = bridge(a,i,raw[key],prices,events[key],days,compound=compound)
                        if factor is None and resolver is not None:
                            route,factor=resolver(key,a,i,route,bars=raw[key],tape=prices,days=days)
                        if factor is None:
                            failures.append(dict(rule=rule,id=key,first=days[a+1],last=days[i],
                                                 reason=route,observations=i-a))
                            i += 1
                            continue
                        evidence[key,a,i] = [key,days[a],days[i],route,factor]
                        gross *= factor
                    i += 1
                require(isfinite(gross) and gross>0,"Invalid period multiple")
                if not failures:
                    basket[key] = ("endpoint",gross)
        if failures:
            continue
        result = account(orders,periods,"endpoint",plan["bp"],plan["count"])
        require("block" not in result,"Unexpected endpoint failure")
        legs.append({k:result[k] for k in ("nav","fees","turnover","path")})
    if failures:
        counts[failures[0]["reason"]] += 1
        if issues is not None:
            issues.append(dict(plan=plan,failures=failures))
        return None
    require(evidence and len(legs)==2,"Expected a new paired result")
    return dict(plan=plan,intervals=list(evidence.values()),legs=legs)


def run(root,wide,history,out,diagnostics=None,*,compound=False):
    issues=[]
    report = wide/"review-72.json"
    checked(report,REPORT)
    checked(root/"execution.json",PARENT)
    meta = json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    packet = json.loads(report.read_bytes())
    require(packet["source"]==PARENT,"Wrong blocker release")
    plans = [r["plan"] for r in packet["rows"]
             if set(r["reasons"])<=ROUTES]
    require(len(plans)==len({json.dumps(p,sort_keys=True) for p in plans})==55,
            "Unexpected interval grid")
    completed,counts = [],Counter()
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        folders = check_inputs(db,history)
        inventory(db,history,meta["markets"]["US"]["days"])
        for market,folder in (("US",history/"breadth-v14"),("TO",folders["TO"])):
            scope = meta["markets"][market]
            days = scope["days"]
            cash,_ = supplemental(wide,PARENT,market,days)
            checked(root/f"{market}.parquet",scope["sha256"])
            db.read_parquet(str(root/f"{market}.parquet")).create_view("t",replace=True)
            db.read_parquet(str(folder/"bars-*.parquet")).create_view("b",replace=True)
            bind_actions(db,market,folder)
            selected = [p for p in plans if p["market"]==market]
            ids = {k for p in selected for book in targets(db,p,days,schedule(days,p)[0]).values()
                   for group in book.values() for k,_,_ in group}
            db.execute("create or replace temp table wanted as select unnest(?) id",[sorted(ids)])
            tape,raw,events = defaultdict(dict),defaultdict(dict),defaultdict(set)
            for k,day in db.sql("select id,ex_date from a semi join wanted using(id)").fetchall():
                events[k].add(str(day))
            for k,i,px,ret in db.sql("select id,i,px,ret from t semi join wanted using(id)").fetchall():
                require(i not in tape[k],"Repeated strict mark")
                tape[k][i] = (px,ret)
            for k,i,*bar in db.sql("""select id,i,px,adj,status,volume,recovered,unmatched
                    from b semi join wanted using(id)""").fetchall():
                require(i not in raw[k],"Repeated raw mark")
                raw[k][i] = bar
            for p in selected:
                result = simulate(p,db,days,tape,raw,events,cash,counts,issues,compound)
                if result:
                    completed.append(result)
    routes = Counter("+".join(sorted({x[3] for x in r["intervals"]})) for r in completed)
    require(sum(counts.values())+len(completed)==len(plans),"Pilot count mismatch")
    summary = dict(screened=len(plans),routes=routes,first_failure=counts,promotions=0)
    with out.open("x") as f:
        json.dump(dict(source=PARENT,silver=RELEASE,mode="compound-pilot" if compound else "interval-only",report=REPORT,summary=summary,results=completed),f,allow_nan=False)
    if diagnostics:
        with diagnostics.open("x") as f:
            json.dump(dict(report=REPORT,blocked=issues),f)
    print(summary)


if __name__=="__main__":
    compound=sys.argv[-1]=="--compound"
    args=sys.argv[1:-1] if compound else sys.argv[1:]
    require(len(args) in (4,5),"Expected ROOT WIDE HISTORY OUT [DIAGNOSTICS] [--compound]")
    run(*map(Path,args),compound=compound)
