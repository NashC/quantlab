"""Enumerate all missing evidence on the fixed Silver grid without substituting holdings."""
from collections import Counter,defaultdict
from itertools import product
from pathlib import Path
import json
import sys

import duckdb

from quantlab.gold_holding_batch import raw_files
from quantlab.gold_lab import checked,schedule,targets
from quantlab.gold_silver import supplemental,PARENT
from quantlab.historian import require


REVIEW={"US":"f896a14d48c3eb5989a0ecd0924bf39f5f326e6a13abe5a27fb5698a98d96614",
        "TO":"54c760fa66e9705256c6f5ae6ce6753aca6895d003697c3e011defa9b619eae2"}


def inspect(book,periods,scope,tape,marks,causes,count):
    missing=set()
    for start,end in periods:
        if len(book[start])!=count:
            missing.add(("underfilled",start,0))
        for key,_,_ in book[start]:
            for i in range(start,end+1):
                if i in tape[key]:
                    continue
                if i==start:
                    reason="entry"
                elif i>scope["last"][str(key)]:
                    reason="ended"
                elif i==end:
                    reason="boundary"
                elif (key,i) in marks:
                    continue
                else:
                    reason=causes.get((key,i),"absent")
                missing.add((reason,i,key))
    return sorted(missing)


def run(root,wide,history,out):
    checked(root/"execution.json",PARENT)
    meta=json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    blocked=[]
    all_reasons=Counter()
    isolated=Counter()
    total=0
    with duckdb.connect() as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        raw_files(db,history)
        for market,digest in REVIEW.items():
            scope=meta["markets"][market]
            days=scope["days"]
            review=wide.parent/"checked"/f"{market}-review.parquet"
            checked(review,digest)
            causes={(k,i):reason for k,i,reason in db.execute(
                "select id,i,cause from read_parquet(?)",[str(review)]).fetchall()}
            # The older review covers monthly and top-three selections only.
            # Fill missing evidence directly from this release, not a later archive.
            folder=history/("breadth-v14" if market=="US" else "breadth-v18/TO")
            db.read_parquet(str(folder/"bars-*.parquet")).create_view("bars",replace=True)
            db.read_parquet(str(root/f"{market}.parquet")).create_view("strict",replace=True)
            for k,i,why in db.sql("""select id,i,case when count(*)>1 then 'duplicate'
                      when bool_or(recovered) then 'recovered'
                      when min(volume)<=0 then 'no volume'
                      when min(status)=10 then 'cash review'
                      else 'status '||coalesce(min(status)::varchar,'unknown') end
                    from bars anti join strict using(id,i)
                    semi join (select distinct id from gold) using(id)
                    group by id,i""").fetchall():
                causes.setdefault((k,i),why)
            marks,_=supplemental(wide,PARENT,market,days)
            checked(root/f"{market}.parquet",scope["sha256"])
            tape=defaultdict(set)
            for k,i in db.execute("select id,i from read_parquet(?)",[str(root/f"{market}.parquet")]).fetchall():
                require(0<=i<len(days) and i not in tape[k],"Duplicate or off-calendar strict mark")
                tape[k].add(i)
            for asset,currency,first,last,_ in scope["choices"]:
                for year,freq,count in product(range(max(2011,first),min(2020,last)+1),
                                               ("monthly","quarterly"),(1,3,5,10)):
                    total+=1
                    p=dict(market=market,asset=asset,currency=currency,start=year,end=year,
                           frequency=freq,count=count,bp=5,rule="momentum_63",control="volatility_63",
                           symbols="",members=False,unique=True,estimate=False,tier="silver")
                    fills,end=schedule(days,p)
                    periods=list(zip(fills,fills[1:]+[end],strict=True))
                    legs=[inspect(book,periods,scope,tape,marks,causes,count)
                          for book in targets(db,p,days,fills).values()]
                    reasons=sorted({reason for leg in legs for reason,_,_ in leg})
                    if reasons:
                        all_reasons.update(reasons)
                        if len(reasons)==1:
                            isolated.update(reasons)
                        blocked.append(dict(plan=p,legs=legs,reasons=reasons))
    require((total,len(blocked))==(328,227),"Unexpected grid coverage")
    protected=sum(bool(set(row["reasons"]) & {"entry","boundary","ended","underfilled"})
                  for row in blocked)
    summary=dict(protected=protected,interior_only=len(blocked)-protected,total=total,blocked=len(blocked),overlapping=dict(all_reasons.most_common()),
                 sole_cause=dict(isolated.most_common()))
    with out.open("x") as f:
        json.dump(dict(source=PARENT,summary=summary,rows=blocked),f)
    print(summary)


if __name__=="__main__":
    run(*map(Path,sys.argv[1:]))
