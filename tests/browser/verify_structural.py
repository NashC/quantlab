"""Recount structural shortfalls and changed untraded prices without Lab helpers."""
from collections import Counter,defaultdict
import json
from pathlib import Path
import sys

import duckdb

root,wide=map(Path,sys.argv[1:])
plans=json.loads((wide/"world74.json").read_bytes())["rows"]
report=json.loads((wide/"structural83.json").read_bytes())
meta=json.loads((root/"execution.json").read_bytes())
evidence=json.loads((wide/"evidence83.json").read_bytes())
db=duckdb.connect()
db.read_parquet(str(root/"gold.parquet")).create_view("g")
lines=defaultdict(list)
local=Counter()
for m,a,c,i,k,isin,flag,n in db.sql("""select market,asset_class,currency,k,id,isin,
        cash_flag,isin_lines from g where market not in ('US','TO')""").fetchall():
    local[m,c,i,isin]+=1
    lines[m,a,c,i].append((isin,flag,n))
for row in report["rows"]:
    p=plans[row["index"]]["plan"]
    m,c=p["market"],p["currency"]
    days=meta["markets"][m]["days"]
    active=[i for i,d in enumerate(days) if d[:4]==str(p["start"]) and days[i-1][:7]!=d[:7]]
    sizes=[]
    for i in active[::3 if p["frequency"]=="quarterly" else 1]:
        choices=lines[m,p["asset"],c,i]
        sizes.append([sum(n==1 and not flag for _,flag,n in choices),
                      sum(not flag and local[m,c,i,s]==1 for s,flag,n in choices),
                      len({s for s,_,_ in choices}),len(choices)])
    assert list(map(min,zip(*sizes)))==row["minimum"]
assert len(report["rows"])==2285
for m,market in evidence["volume"].items():
    days=meta["markets"][m]["days"]
    db.read_parquet(str(next((wide/"history77").glob("*/"+m))/"bars-*.parquet"),
                    union_by_name=True).create_view("b",replace=True)
    for x in market["intervals"]:
        a,b=days.index(x["start"]),days.index(x["stop"])
        changes=db.execute("""with prices as (select i,volume,px,adj,
            last_value(if(volume>0,px,null) ignore nulls) over w prior_px,
            last_value(if(volume>0,adj,null) ignore nulls) over w prior_adj
            from b where id=? and i between ? and ?
            window w as (order by i rows between unbounded preceding and current row))
            select px/prior_px,adj/prior_adj from prices where volume=0
            and (px<>prior_px or adj<>prior_adj)""",[x["id"],a,b]).fetchall()
        assert len(changes)==x["changes"]
        assert ("basis discrepancy" if any(abs(p-q)>1e-4 for p,q in changes)
                else "extreme move" if any(abs(p-1)>=.2 for p,_ in changes)
                else "untraded repricing")==x["reason"]
print("Verified",len(report["rows"]),"structural records and",
      sum(v["distinct"] for v in evidence["volume"].values()),"changed intervals")
