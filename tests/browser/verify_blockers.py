"""Independent monthly listing and portfolio reconstruction using SQL ranks."""
from collections import Counter,defaultdict
import json
from pathlib import Path
import sys
import duckdb

root,wide=map(Path,sys.argv[1:])
grid=json.loads((wide/"world74.json").read_bytes())["rows"]
report=json.loads((wide/"coverage77.json").read_bytes())
paths=json.loads((wide/"dividend-expansion73.json").read_bytes())["paths"]
meta=json.loads((root/"execution.json").read_bytes())
counts=Counter()
seen=set()
with duckdb.connect() as db:
    db.read_parquet(str(root/"gold.parquet")).create_view("g")
    for m,market in report["markets"].items():
        scope=meta["markets"][m]
        days=scope["days"]
        fills=defaultdict(dict)
        end={}
        for i,d in enumerate(days):
            year=int(d[:4])
            fills[year].setdefault(d[:7],i)
            end[year]=i
        ok=defaultdict(set)
        db.read_parquet(str(root/(m+".parquet"))).create_view("t",replace=True)
        for k,i in db.sql("select id,i from t").fetchall():
            ok[k].add(i)
        cash={(x["id"],days.index(pay[0])) for x in paths[m] if x["level"]!="review"
              for pay in x["payments"]}
        v,=db.execute("select distinct vintage from g where market=?",[m]).fetchone()
        db.read_parquet(str(wide/f"history77/breadth-v{v}"/m/"bars-*.parquet"),
                        union_by_name=True).create_view("b",replace=True)
        raw=defaultdict(list)
        for k,i,s,volume,recovered in db.sql("from b anti join t using(id,i) select id,i,status,volume,recovered").fetchall():
            raw[k,i].append((s,volume,recovered))

        def reason(k,i,start,stop):
            if i==start:return "entry"
            if i>scope["last"][str(k)]:return "ended"
            if i==stop:return "boundary"
            if (k,i) in cash:return None
            bars=raw[k,i]
            if not bars:return "absent"
            if len(bars)>1:return "duplicate"
            s,volume,recovered=bars[0]
            if recovered:return "recovered"
            if volume<=0 or s==2:return "volume sequence"
            return {3:"absent",10:"cash"}.get(s,"status "+str(s))

        books=defaultdict(list)
        for local,condition in enumerate(("isin_lines=1","local_count=1")):
            for j,sort in enumerate(("momentum_63 desc","volatility_63 asc")):
                sql=f"""with sizes as (
                  select isin,currency,strftime(fill,'%Y-%m') mon,count(distinct id) local_count
                  from g where market=? group by all)
                  select asset_class,g.currency,k,id from g join sizes s
                  on g.isin=s.isin and g.currency=s.currency and strftime(g.fill,'%Y-%m')=s.mon
                  where market=? and cash_flag='' and {condition}
                  qualify row_number() over(partition by asset_class,g.currency,k order by {sort},id)<=10
                  order by {sort},id"""
                for a,c,i,k in db.execute(sql,[m,m]).fetchall():
                    books[local,j,a,c,i].append(k)
        for record in market["records"]:
            idx=record["index"]
            assert idx not in seen
            seen.add(idx)
            p=grid[idx]["plan"]
            assert p["market"]==m
            y=p["start"]
            dates=list(fills[y].values())[::1 if p["frequency"]=="monthly" else 3]+[end[y]]
            for local in (0,1):
                complete=True
                for j in (0,1):
                    missing=set()
                    for a,b in zip(dates,dates[1:]):
                        names=books[local,j,p["asset"],p["currency"],a][:p["count"]]
                        if len(names)<p["count"]:missing.add(("underfilled",0,a))
                        for k in names:
                            for i in set(range(a,b+1))-ok[k]:
                                cause=reason(k,i,a,b)
                                if cause:missing.add((cause,k,i))
                    if not local:assert missing==set(map(tuple,record["legs"][j])),(idx,j)
                    complete &= not missing
                if local:
                    assert complete==record["local_complete"]
                    counts["local"]+=complete
                else:counts["baseline"]+=complete
assert len(seen)==3624 and counts=={"baseline":512,"local":522}
print("All failure records and both listing simulations matched",counts)
