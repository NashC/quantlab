"""Paired international dividend coverage. No price or selection substitutions."""
from collections import Counter, defaultdict
from itertools import product
from pathlib import Path
import json
import sys

import duckdb

from quantlab.gold_lab import checked, leg, schedule, targets, validate
from quantlab.gold_silver import PARENT, WORLD_RELEASE, international, international_counts, international_inputs
from quantlab.historian import require


def run(root,wide,out):
    checked(root/"execution.json",PARENT)
    meta=json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    paths,_=international_inputs(wide,PARENT)
    supported=international_counts(paths)
    rows=[]
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        for m,scope in sorted(meta["markets"].items()):
            if m in ("US","TO"):
                continue
            days=scope["days"]
            checked(root/f"{m}.parquet",scope["sha256"])
            db.read_parquet(str(root/f"{m}.parquet")).create_view("tape",replace=True)
            data=defaultdict(dict)
            for k,i,r,px in db.sql("select id,i,ret,px from tape").fetchall():
                require(i not in data[k],"Duplicate strict observation")
                data[k][i]=(r,px)
            marks=international(wide,PARENT,m,days)[0] if m in supported else {}
            require(all(i not in data[k] for k,i in marks),"Dividend overlaps strict prices")
            for asset,currency,first,last,_ in scope["choices"]:
                for year,freq,count in product(range(max(2011,first),min(2020,last)+1),
                                               ("monthly","quarterly"),(1,3,5,10)):
                    p=dict(market=m,asset=asset,currency=currency,start=year,end=year,
                           frequency=freq,count=count,bp=5,rule="momentum_63",control="volatility_63",
                           symbols="",members=False,unique=True,estimate=False)
                    validate(p,meta)
                    fills,end=schedule(days,p)
                    strict=[]
                    trial=[]
                    used=set()
                    for metric,book in targets(db,p,days,fills).items():
                        def replay(plan,overlay):
                            return leg(book,metric,plan,scope,fills,end,data,meta["estimates"],mark_returns=overlay)
                        base=replay(p,None)
                        strict.append("reason" not in base)
                        result=base if strict[-1] or not marks else replay(
                            dict(p,tier="silver",international=True),marks)
                        trial.append("reason" not in result)
                        if trial[-1]:
                            used.update((k,i) for k,_,i in result.get("used_marks",[]))
                    require(len(trial)==2 and (trial==strict or used),"Unexplained coverage change")
                    status="strict" if all(strict) else "added" if all(trial) else "blocked"
                    rows.append(dict(plan=p,strict=strict,trial=trial,status=status,used=sorted(used)))
    require(len(rows)==len({json.dumps(x["plan"],sort_keys=True) for x in rows})==3624,
            "Unexpected comparison grid")
    totals=Counter(x["status"] for x in rows)
    print(totals,"legs",sum(sum(x["strict"]) for x in rows),sum(sum(x["trial"]) for x in rows))
    print("added by market",Counter(x["plan"]["market"] for x in rows if x["status"]=="added"))
    with out.open("x") as f:
        json.dump(dict(source=PARENT,release=WORLD_RELEASE,summary=totals,rows=rows),f)


if __name__=="__main__":
    run(*map(Path,sys.argv[1:]))
