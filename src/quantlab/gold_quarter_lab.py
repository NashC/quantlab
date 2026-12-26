"""Isolated quarterly discovery runs. No authority to modify Gold or fill absent prices."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from math import isfinite
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

import duckdb

from quantlab.gold_event_readiness import BATCH
from quantlab.gold_event_review import require
from quantlab.gold_lab import checked, schedule
from quantlab.gold_reviewed import PARENT

RULES=("momentum_63","momentum_126","momentum_252","volatility_63","equal")
POLICIES=("strict","cash","gross")
COST=5


def select(names,metric,n=10):
    require(metric in RULES and len(names)>=n and len({x["id"] for x in names})==len(names))
    if metric=="equal":
        return sorted(names,key=lambda x:x["id"])
    direction=1 if metric=="volatility_63" else -1
    require(all(isfinite(x[metric]) for x in names))
    return sorted(names,key=lambda x:(direction*x[metric],x["id"]))[:n]


def dated(package,days,starts):
    # Deliberately no join to subsequent executions, final trading dates or current status.
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(package/"gold.parquet")).create_view("signals")
        rows=db.execute("""select id,code,k,signal,fill,momentum_63,momentum_126,momentum_252,volatility_63
            from signals where market='US' and currency='USD' and asset_class='Common Stock'
            and us_member and cash_flag='' and k in (select unnest(?)) order by k,id""",[starts])
        fields=[d[0] for d in rows.description]
        by_date=defaultdict(list)
        for values in rows.fetchall():
            item=dict(zip(fields,values,strict=True))
            k=item["k"]
            require(str(item["signal"])==days[k-1] and str(item["fill"])==days[k])
            by_date[k].append(item)
    return {k:{m:select(by_date[k],m) for m in RULES} for k in starts}


def simulate(selected,first,last,tape,marks,policy):
    require(policy in POLICIES and first<last and selected)
    ids={x["id"]:x["code"] for x in selected}
    require(len(ids)==len(selected))
    missing=[code for key,code in ids.items() if (key,first) not in tape]
    result=dict(size=len(ids),cash=missing,marks=[])
    def block(code,i,reason):
        return dict(result,block=dict(code=code,i=i,reason=reason))
    if missing and (policy=="strict" or len(missing)==len(ids)):
        return block(missing[0],first,"missing entry")
    held={key:1. for key in ids if (key,first) in tape}
    # Fractional allocation, unfilled slots stay in cash. Fee applied only to purchases.
    start=1/(1+COST/10000*len(held)/len(ids))
    path=[start]
    for i in range(first+1,last+1):
        for key in held:
            r=tape.get((key,i))
            if r is None and policy=="gross" and i<last and (key,i) in marks:
                r=marks[key,i]
                result["marks"].append([ids[key],i])
            if r is None:
                return block(ids[key],i,"missing final mark" if i==last else "missing holding mark or exit")
            require(isfinite(r) and r> -1)
            held[key]*=1+r
        path.append(start*(sum(held.values())+len(missing))/len(ids))
    require(all(isfinite(x) and x>0 for x in path))
    peak=1
    loss=0
    for x in path:
        peak=max(peak,x)
        loss=max(loss,1-x/peak)
    return dict(result,net=path[-1]-1,loss=loss,fee=1-start)


def scenarios(folder,days):
    checked(folder/"batch.json",BATCH)
    rows=json.loads((folder/"batch.json").read_bytes())["dividends"]
    index={day:i for i,day in enumerate(days)}
    eligible=[x for x in rows if x["result"] in ("external reference","internal agreement")
              and not x["trade_required"]]
    marks={(x["id"],index[x["day"]]):x["gross"] for x in eligible}
    require(len(marks)==len(eligible))
    return marks


def build(package,folder):
    checked(package/"execution.json",PARENT)
    meta=json.loads((package/"execution.json").read_bytes())
    scope=meta["markets"]["US"]
    checked(package/"gold.parquet",meta["signals"])
    checked(package/"US.parquet",scope["sha256"])
    days=scope["days"]
    fills,end=schedule(days,dict(start=2011,end=2020,frequency="quarterly"))
    runs=[]
    with ThreadPoolExecutor(max_workers=2) as pool:
        selection=pool.submit(dated,package,days,fills)
        marks=scenarios(folder,days)
        book=selection.result()
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(package/"US.parquet")).create_view("tape")
        for k,stop in zip(fills,fills[1:]+[end+1],strict=True):
            rows=db.execute("select id,i,ret from tape where i>=? and i<?",[k,stop]).fetchall()
            tape={(key,i):ret for key,i,ret in rows}
            require(len(tape)==len(rows))
            for metric,selected in book[k].items():
                for policy in POLICIES:
                    result=simulate(selected,k,stop-1,tape,marks,policy)
                    if "block" in result:
                        result["block"]["day"]=days[result["block"].pop("i")]
                    result["marks"]=[[code,days[i]] for code,i in result["marks"]]
                    runs.append(dict(rule=metric,policy=policy,signal=days[k-1],start=days[k],
                                     end=days[stop-1],eligible=len(book[k]["equal"]),
                                     names=[x["code"] for x in selected] if metric!="equal" else [],**result))
    report=dict(snapshot=PARENT,batch=BATCH,fee_bp=COST,execution_authorized=False,runs=runs)
    with NamedTemporaryFile("w",dir=folder,delete=False) as f:
        f.write(json.dumps(report,allow_nan=False,sort_keys=True))
    Path(f.name).replace(folder/"quarters.json")
    return report


if __name__=="__main__":
    report=build(*map(Path,sys.argv[1:]))
    for policy in POLICIES:
        print(policy,[sum("net" in r and r["rule"]==m and r["policy"]==policy for r in report["runs"]) for m in RULES])
