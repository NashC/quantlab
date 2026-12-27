"""Independent eligibility test using set differences on whole holding periods."""
from collections import Counter,defaultdict
import json
from pathlib import Path
import sys
import duckdb

root,wide,grid=map(Path,sys.argv[1:])
rows=json.loads(grid.read_bytes())["rows"]
meta=json.loads((root/"execution.json").read_bytes())
evidence=json.loads((wide/"dividend-expansion73.json").read_bytes())["paths"]
totals=Counter()
with duckdb.connect() as db:
    db.read_parquet(str(root/"gold.parquet")).create_view("g")
    for m,paths in evidence.items():
        days=meta["markets"][m]["days"]
        positions={day:i for i,day in enumerate(days)}
        cash=defaultdict(set)
        for x in paths:
            if x["level"]!="review":
                for day,*_ in x["payments"]:
                    cash[x["id"]].add(positions[day])
        db.read_parquet(str(root/(m+".parquet"))).create_view("t",replace=True)
        traded=defaultdict(set)
        for k,i in db.sql("select id,i from t where px>0 and ret>-1 and isfinite(ret) and isfinite(px)").fetchall():
            traded[k].add(i)
        ranks=defaultdict(list)
        for asset,currency,i,k,mom,vol in db.execute("""select asset_class,currency,k,id,
                momentum_63,volatility_63 from g where market=? and isin_lines=1 and cash_flag=''""",[m]).fetchall():
            ranks[asset,currency,i].append((-mom,vol,k))
        for row in rows:
            p=row["plan"]
            if p["market"]!=m:
                continue
            dates=[i for i,d in enumerate(days) if d[:4]==str(p["start"])]
            starts=list(dict.fromkeys(days[i][:7] for i in dates))
            fills=[next(i for i in dates if days[i][:7]==month) for month in starts]
            if p["frequency"]=="quarterly":
                fills=fills[::3]
            for j in range(2):
                strict=silver=True
                for a,b in zip(fills,fills[1:]+[dates[-1]],strict=True):
                    basket=sorted(ranks[p["asset"],p["currency"],a],key=lambda x:(x[j],x[2]))[:p["count"]]
                    if len(basket)!=p["count"]:
                        strict=silver=False
                        break
                    for _,_,k in basket:
                        missing=set(range(a,b+1))-traded[k]
                        if missing:
                            strict=False
                            if a in missing or b in missing or missing-cash[k]:
                                silver=False
                assert (strict,silver)==(row["strict"][j],row["trial"][j]),(p,j)
            actual="strict" if all(row["strict"]) else "added" if all(row["trial"]) else "blocked"
            assert row["status"]==actual
            assert all(not before or after for before,after in zip(row["strict"],row["trial"],strict=True))
            totals[actual]+=1
assert totals=={"strict":366,"added":146,"blocked":3112}
print(totals)
