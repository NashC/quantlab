"""Rebuild frozen selections, gap multiples and account costs without Lab helpers."""
from datetime import date
from decimal import Decimal as D
import json
from pathlib import Path
import sys

import duckdb


def close(a,b):
    assert abs(a-b)<D("1e-10"), (a,b)


root,wide=map(Path,sys.argv[1:3])
compound=sys.argv[3:]==['--compound']
swiss=sys.argv[3:]==['--swiss']
expanded=sys.argv[3:]==['--global']
international=swiss or expanded or sys.argv[3:]==['--international']
filename="evidence83.json" if swiss else "global83.json" if expanded else "market-intervals.json" if international else ("compound73.json" if compound else "interval-review.json")
report=json.loads((wide/filename).read_bytes(),parse_float=D)
if swiss:
    report["markets"]={"SW":{"results":report["swiss"],"blocked":[],"tested":16}}
folders={"US":"breadth-v14","TO":"breadth-v18/TO"}
if international:
    report["results"]=[x for m in report["markets"].values() for x in m["results"]]
    folders={m:next((wide/"history77").glob("*/"+m)) for m in report["markets"]}
    grid=json.loads((wide/"world74.json").read_bytes())["rows"]
    assert len({x["index"] for x in report["results"]})==(16 if swiss else 227 if expanded else 48)
    for venue,group in report["markets"].items():
        items=group["results"]+group["blocked"]
        assert len(items)==len({x["index"] for x in items})==group["tested"]
        for item in items:
            original=grid[item["index"]]
            assert original["status"]=="blocked" and original["plan"]==item["plan"]
            assert item["plan"]["market"]==venue
meta=json.loads((root/"execution.json").read_bytes())
db=duckdb.connect()
db.read_parquet(str(root/"gold.parquet")).create_view("g")
cash=wide.parent.parent/"cash-reconciliation/sensitivity.parquet"
db.read_parquet(str(cash)).create_view("c")
periods=holdings=0
for market,folder in folders.items():
    days=meta["markets"][market]["days"]
    rows=[r for r in report["results"] if r["plan"]["market"]==market]
    if not rows:continue
    ids=sorted({k for row in rows for leg in row["legs"] for step in leg["path"]
                for k,_,_ in step["holdings"]})
    db.read_parquet(str(root/(market+".parquet"))).create_view("t",replace=True)
    base=folder if international else wide/"pilot-inputs"/folder
    db.read_parquet(str(base/"bars-*.parquet"),union_by_name=True).create_view("b",replace=True)
    credits={}
    if international:
        db.read_parquet(str(base/"all_actions.parquet")).create_view("actions",replace=True)
        for item in rows:
            for k,first,last,route,mult in item["intervals"]:
                actions=db.execute("""select ex_date::date,kind,amount,wrong_unit,receipt from actions where id=? and ex_date::date
                    between ?::date and ?::date""",[k,first,days[days.index(last)+1]]).fetchall()
                a,z=days.index(first),days.index(last)
                credit=D(0)
                if actions:
                    assert swiss and len(actions)==1
                    day,kind,cash,wrong,ref=actions[0]
                    assert kind=="cash" and not wrong and cash>0 and ref
                    if first<str(day)<=last:
                        credit=D(str(cash))
                        credits[k,z]=credit
                    else:
                        t=days.index(str(day))
                        (prev,px,ret),=db.execute("""select x.px,y.px,y.ret from b x join t y
                            on x.id=y.id and x.i=y.i-1 where y.id=? and y.i=?""",[k,t]).fetchall()
                        assert abs((px+cash)/prev-1-ret)<1e-10
                bars=db.execute("select i,px,adj,volume,status from b where id=? and i between ? and ? order by i",
                                [k,a,z+1]).fetchall()
                assert bars[0][0]==a and bars[-1][0]==z+1 and bars[-2][0]==z
                assert all(bars[i][3]>0 for i in (0,-2,-1))
                if route=="missing":
                    assert len(bars)==3 and bars[1][4]==3
                else:
                    assert len(bars)==z-a+2
                    for prior,current in zip(bars,bars[1:]):
                        if current[3]==0:assert current[1:3]==prior[1:3]
                close(mult,(D(str(bars[-2][1]))+credit)/D(str(bars[0][1])))
    prices={(k,i):D(str(px)) for k,i,px in db.execute(
        "select id,i,px from b where id in (select unnest(?))",[ids]).fetchall()}
    changes={(k,i):D(str(r))+1 for k,i,r in db.execute(
        "select id,i,ret from t where id in (select unnest(?))",[ids]).fetchall()}
    payments={(k,i):1+D(str(amount))/D(str(prev))+(D(str(px))-D(str(prev)))/D(str(prev))
              for k,i,amount,px,prev in db.execute(
        "select id,i,amount,px,prior_px from c where market=? and id in (select unnest(?))",
        [market,ids]).fetchall() if prev and amount and px}
    for row in rows:
        p=row["plan"]
        active=[i for i,d in enumerate(days) if d.startswith(str(p["start"]))]
        starts=list(dict.fromkeys(days[i][:7] for i in active))
        dates=[next(i for i in active if days[i][:7]==m) for m in starts]
        dates=dates[::3 if p["frequency"]=="quarterly" else 1]+[active[-1]]
        gaps={(k,days.index(a)+1):days.index(b) for k,a,b,_,_ in row["intervals"]}
        seen=set()
        for leg,order in zip(row["legs"],["momentum_63 desc","volatility_63 asc"],strict=True):
            nav=D(1)
            fees=turn=D(0)
            book={}
            for step,a,b in zip(leg["path"],dates[:-1],dates[1:],strict=True):
                assert (step["start"],step["end"])==(days[a],days[b])
                ranked=db.execute(f"""select id from g where market=? and asset_class=? and
                    currency=? and isin_lines=1 and cash_flag='' and k=? order by {order},id limit ?""",
                    [market,p["asset"],p["currency"],a,p["count"]]).fetchall()
                selected={k for k, in ranked}
                assert selected=={k for k,_,_ in step["holdings"]} and len(selected)==p["count"]
                fee=D(0)
                for _ in range(15):
                    size=(nav-fee)/len(selected)
                    traded=sum(abs(book.get(k,0)-(size if k in selected else 0)) for k in selected|book.keys())
                    fee=traded*D("0.0005")
                if book:
                    turn+=traded/nav/2
                fees+=fee
                close(fee,step["cost"])
                book={}
                for k,_,expected in step["holdings"]:
                    assert (k,a) in changes and (k,b) in changes
                    multiple=D(1)
                    i=a+1
                    while i<=b:
                        if (k,i) in changes:
                            multiple*=changes[k,i]
                        elif (k,i) in gaps:
                            seen.add((k,i))
                            j=gaps[k,i]
                            assert a<i<j<b and (k,i-1) in changes and (k,j+1) in changes
                            multiple*=(prices[k,j]+credits.get((k,j),0))/prices[k,i-1]
                            i=j
                        else:
                            multiple*=payments[k,i]
                        i+=1
                    close(multiple,expected)
                    book[k]=size*multiple
                    holdings+=1
                value=sum(book.values())
                close(value/nav-1,step["net_return"])
                nav=value
                close(nav,step["nav"])
                periods+=1
            close(fees,leg["fees"])
            close(nav,leg["nav"])
            elapsed=(date.fromisoformat(days[dates[-1]])-date.fromisoformat(days[dates[0]])).days
            close(turn*D("365.25")/elapsed,leg["turnover"])
        assert seen==set(gaps)
assert (len(report["results"]),periods)==((16,256) if swiss else (227,3592) if expanded else (48,768) if international else (38,608) if compound else (32,512))
print("Verified",periods,"periods and",holdings,"holding multiples")
