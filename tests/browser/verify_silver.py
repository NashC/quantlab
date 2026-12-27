"""Paired frozen Lab verification. Run with execution-v2 and the market-wide directory."""
from collections import Counter
from decimal import Decimal as D
from pathlib import Path
from itertools import product
import json
import sys
from types import SimpleNamespace
from time import perf_counter

import duckdb
from quantlab.gold_lab import dispatch

from datetime import date
from statistics import stdev
import subprocess


def audit(packet,accounts,bp):
    days=packet["days"]
    years=(date.fromisoformat(days[-1])-date.fromisoformat(days[0])).days/365.25
    checked=0
    for leg,js in zip(packet["legs"],accounts,strict=True):
        if "reason" in leg:
            assert js=={"reason":leg["reason"]}
            continue
        assert not leg["events"]
        nav=peak=1.
        fees=turnover=draw=0.
        held={}
        daily=[]
        for i,day in enumerate(days):
            start=nav
            if i:
                held={k:x*(1+leg["values"][k][i]) for k,x in held.items()}
                nav=sum(held.values())
            if day in leg["orders"]:
                order=leg["orders"][day]
                assert order["signal"]<day
                names=order["ids"]
                weights=order.get("weights",{k:1/len(names) for k in names})
                keys=held.keys()|weights.keys()
                lo,hi=0.,nav
                for _ in range(50):
                    after=(lo+hi)/2
                    traded=sum(abs(held.get(k,0)-after*weights.get(k,0)) for k in keys)
                    if after+traded*bp/10000>nav:
                        hi=after
                    else:
                        lo=after
                fees+=nav-after
                if i:
                    turnover+=traded/(2*nav)
                held={k:after*w for k,w in weights.items()}
                nav=after
            assert abs(nav-js["path"][i])<1e-9
            daily.append(nav/start-1)
            peak=max(peak,nav)
            draw=max(draw,1-nav/peak)
        for key,value in dict(nav=nav,cagr=nav**(1/years)-1,fees=fees,turnover=turnover/years,
                              drawdown=draw,volatility=stdev(daily)*252**.5).items():
            assert abs(js[key]-value)<1e-9,(key,js[key],value)
        checked+=1
    return checked


def compare_accounts(packets):
    script="""require('./src/quantlab/etf_local_cost.js');require('./src/quantlab/etf_gold.js');
    const jobs=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(jobs.map(([packet,bp])=>goldReplay(packet,bp))));"""
    accounts=json.loads(subprocess.check_output(["node","-e",script],input=json.dumps(packets).encode()))
    return sum(audit(packet,js,bp) for (packet,bp),js in zip(packets,accounts,strict=True))

def signature(p):
    return tuple(p[k] for k in ("market","asset","currency","start","frequency","count"))

jobs=[]
root,wide=map(Path,sys.argv[1:3])
studio=SimpleNamespace(root=root,gold_folder=root,silver_folder=wide)
if len(sys.argv)==4:
    grid=json.loads(Path(sys.argv[3]).read_bytes())
    catalog=dispatch(studio,dict(action="gold_catalog"))
    for row in grid["rows"]:
        if row["status"]!="added":
            continue
        p=dict(row["plan"],tier="silver",international=True)
        packet=dispatch(studio,dict(action="gold_replay",snapshot=catalog["snapshot"],plan=p))
        assert packet["silverRelease"]==grid["release"]
        assert [x is None for x in packet["strictReasons"]]==row["strict"]
        assert all("reason" not in l for l in packet["legs"])
        assert any(l["distributions"] for l in packet["legs"])
        jobs.append((packet,p["bp"]))
    assert len(jobs)==146
    print("Validated international accounts",compare_accounts(jobs))
    sys.exit(0)
report=wide/"blocked-silver-complete.json"
failures={}
if report.exists():
    rows=json.loads(report.read_bytes())["rows"]
    failures={signature(row["plan"]):[bool(x) for x in row["legs"]] for row in rows}
    assert len(failures)==len(rows)==227
catalog=dispatch(studio,dict(action="gold_catalog"))
results=Counter()
elapsed=[]
with duckdb.connect() as db:
    db.read_parquet(str(wide.parent.parent/"cash-reconciliation/sensitivity.parquet")).create_view("saved")
    for market in ("TO","US"):
        for asset,currency,first,last,_ in catalog["markets"][market]:
            for year in range(max(2011,first),min(2020,last)+1):
                for frequency,count in product(('monthly','quarterly'),(1,3,5,10)):
                    p=dict(market=market,asset=asset,currency=currency,start=year,end=year,
                           frequency=frequency,bp=5,count=count,symbols="",members=False,unique=True,
                           estimate=False,rule="momentum_63",control="volatility_63")
                    def run(plan):
                        return dispatch(studio,dict(action="gold_replay",snapshot=catalog["snapshot"],plan=plan))
                    gold=run(p)
                    start=perf_counter()
                    silver=run(dict(p,tier="silver"))
                    if report.exists():
                        assert failures.pop(signature(p),[False,False])==["reason" in l for l in silver["legs"]],p
                    elapsed.append(perf_counter()-start)
                    jobs.extend([(gold,p["bp"]),(silver,p["bp"])])
                    assert gold["days"]==silver["days"] and silver["silverRelease"]==catalog["silverRelease"]
                    assert [leg.get("reason") for leg in gold["legs"]]==silver["strictReasons"]
                    for strict,trial in zip(gold["legs"],silver["legs"],strict=True):
                        if not strict.get("reason"):
                            assert trial==dict(strict,distributions=[])
                        if trial.get("reason"):
                            continue
                        for e in trial["distributions"]:
                            (prev,px,cash,ref),=db.execute("""select prior_px,px,amount,receipt
                                from saved where market=? and id=? and ex_date=?""",
                                [market,e["id"],e["day"]]).fetchall()
                            expected=(D(str(px))+D(str(cash)))/D(str(prev))-1
                            assert ref==e["receipt"] and e["day"] not in trial["orders"]
                            idx=gold["days"].index(e["day"])
                            assert idx<len(gold["days"])-1
                            assert abs(D(str(trial["values"][str(e["id"])][idx]))-expected)<D("1e-10")
                    results["blocked" if any("reason" in l for l in silver["legs"])
                            else "added" if any(silver["strictReasons"]) else "unchanged"]+=1
assert not failures
custom=run(dict(p,market="US",asset="ETF",currency="USD",start=2017,end=2017,
                frequency="monthly",rule="custom",symbols="SPY BIL",weights="80 20",cap=100,
                control="passive",benchmark_symbols="SPY",tier="silver"))
strategy,benchmark=custom["legs"]
assert len(strategy["orders"])==len(benchmark["orders"])==12
for day,order in strategy["orders"].items():
    spy,=benchmark["orders"][day]["ids"]
    assert order["weights"][str(spy)]==.8 and sorted(order["weights"].values())==[.2,.8]
jobs.append((custom,5))
print("Verified complete accounts",compare_accounts(jobs))
assert results=={"unchanged":70,"added":31,"blocked":227}
print(results,"Silver server seconds, first / median / p95",elapsed[0],sorted(elapsed)[164],sorted(elapsed)[311])
