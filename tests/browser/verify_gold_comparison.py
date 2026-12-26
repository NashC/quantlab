"""Recalculate the default Gold comparison using independent ranks and fee bisection."""
from datetime import date
import json
from pathlib import Path
from statistics import stdev
import subprocess
import sys
from types import SimpleNamespace

import duckdb

from quantlab.gold_lab import dispatch

root=Path(sys.argv[1])
studio=SimpleNamespace(root=root,gold_folder=root)
plan=dict(market="US",asset="ETF",currency="USD",rule="momentum_63",control="volatility_63",
          count=3,frequency="monthly",start=2020,end=2020,bp=5,members=False,unique=False,estimate=False,symbols="")
snapshot=dispatch(studio,dict(action="gold_catalog"))["snapshot"]
packet=dispatch(studio,dict(action="gold_replay",plan=plan,snapshot=snapshot))
js="""require('./src/quantlab/etf_local_cost.js');require('./src/quantlab/etf_gold.js');
console.log(JSON.stringify(goldReplay(JSON.parse(require('fs').readFileSync(0)),5)))"""
accounts=json.loads(subprocess.check_output(["node","-e",js],input=json.dumps(packet).encode()))
days=json.loads((root/"execution.json").read_bytes())["markets"]["US"]["days"]
indices=[k for k,d in enumerate(days) if d.startswith("2020-")]
assert [days[k] for k in indices]==packet["days"]
with duckdb.connect(config={"threads":2}) as db:
    panel=db.read_parquet(str(root/"gold.parquet")).filter(
        "market='US' and asset_class='ETF' and currency='USD' and year(fill)=2020 and cash_flag=''").df()
    db.read_parquet(str(root/"US.parquet")).create_view("bars")
    for field,report in zip(("momentum_63","volatility_63"),accounts,strict=True):
        ranks=panel.sort_values([field,"id"],ascending=[field=="volatility_63",True])
        book={i:list(g.id[:3]) for i,g in ranks.groupby("k")}
        assert len(book)==12
        keys=sorted({key for ids in book.values() for key in ids})
        tape={(key,i):ret for key,i,ret in db.execute(
            "select id,i,ret from bars where id in (select unnest(?)) and i>=?",[keys,indices[0]]).fetchall()}
        values={}
        peak=1.
        fees=draw=turn=0.
        path=[]
        for i in indices:
            values={k:v*(1+tape[k,i]) for k,v in values.items()}
            if i in book:
                before=sum(values.values()) if values else 1.
                lo,hi=0.,before
                for _ in range(60):
                    net=(lo+hi)/2
                    traded=sum(abs(values.get(k,0)-(net/3 if k in book[i] else 0))
                               for k in set(values).union(book[i]))
                    if net+traded*.0005>before:
                        hi=net
                    else:
                        lo=net
                fees+=traded*.0005
                if values:
                    turn+=traded/before
                values=dict.fromkeys(book[i],net/3)
            nav=sum(values.values())
            path.append(nav)
            peak=max(peak,nav)
            draw=max(draw,1-nav/peak)
        years=(date.fromisoformat(days[indices[-1]])-date.fromisoformat(days[indices[0]])).days/365.25
        returns=[a/b-1 for a,b in zip(path,[1.]+path[:-1])]
        metrics=dict(nav=nav,fees=fees,drawdown=draw,turnover=turn/(2*years),
                     volatility=stdev(returns)*252**.5,cagr=nav**(1/years)-1)
        assert max(abs(a-b) for a,b in zip(path,report["path"],strict=True))<1e-10
        assert all(abs(value-report[name])<1e-10 for name,value in metrics.items())
        print(field,len(path),"marks and all metrics matched")
