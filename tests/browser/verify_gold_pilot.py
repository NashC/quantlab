"""Independent population and numerical checks for the private broad pilot."""
import json
from pathlib import Path
import sys
from datetime import date
from statistics import stdev
import duckdb

root,out=map(Path,sys.argv[1:])
meta=json.loads((root/"execution.json").read_text())
db=duckdb.connect(config={"threads":2})
db.read_parquet(str(root/"gold.parquet")).create_view("g")
identity=json.loads((out/"identity.json").read_text())
previous={}
base=set()
lag=set()
for market,key,isin,asset,unit,fill,signal,lines in db.sql("""select market,id,isin,asset_class,currency,
    fill,signal,isin_lines from g where cash_flag='' and length(isin)=12 order by market,id""").fetchall():
    month=12*fill.year+fill.month
    previous.setdefault((isin,month),(market,key,asset,unit,fill))
    if lines==1:
        base.add((market,key,month))
for market,key,isin,asset,unit,fill,signal in db.sql("""select market,id,isin,asset_class,currency,
    fill,signal from g where cash_flag='' and length(isin)=12""").fetchall():
    month=12*fill.year+fill.month
    choice=previous.get((isin,month-1))
    if choice and choice[:4]==(market,key,asset,unit) and choice[-1]<=signal:
        lag.add((market,key,month))
assert [identity[k] for k in ("baseline","lagged","gained","lost")]==list(map(len,[base,lag,lag-base,base-lag]))
for name in ("prices","pending"):
    db.read_parquet(str(out/"silver"/(name+".parquet"))).create_view(name)
n,lo,hi,m,v=db.sql("""with audit as (select c.id,c.k,count(*) n,
  abs(product(1+r.ret) filter(where r.i>=c.k-63)-1-c.momentum_63) diff,
  abs(stddev_samp(r.ret) filter(where r.i>=c.k-63)*sqrt(252)-c.volatility_63) vol_diff
  from pending c join prices r on c.id=r.id and r.i between c.k-252 and c.k-1
  group by c.id,c.k,c.momentum_63,c.volatility_63)
  select count(*),min(n),max(n),max(diff),max(vol_diff) from audit""").fetchone()
assert (n,lo,hi)==(32031,252,252) and max(m,v)<1e-10
print("Identity sets and Silver candidate signals matched",n)
legs=marks=0
for t in json.loads((out/"grid.json").read_text())["trials"]:
    p=t["plan"]
    market=p["market"]
    days=meta["markets"][market]["days"]
    first=next(k for k,d in enumerate(days) if d.startswith("2020"))
    db.read_parquet(str(root/(market+".parquet"))).create_view("bars",replace=True)
    for j,order in enumerate(("momentum_63 desc","volatility_63 asc")):
        a=t["accounts"][j]
        if not a:
            assert t["reasons"][j]
            continue
        book={}
        for k,key in db.execute(f"""select k,id from g where market=? and asset_class=? and currency=?
            and cash_flag='' and isin_lines=1 and year(fill)=2020 and month(fill) in (1,4,7,10)
            order by k,{order},id""",[market,p["asset"],p["currency"]]).fetchall():
            if len(book.setdefault(k,[]))<3:
                book[k].append(key)
        ids=sorted(set(sum(book.values(),[])))
        bars={(i,k):r for i,k,r in db.execute("select i,id,ret from bars where i>=? and id in (select unnest(?))",
                                              [first,ids]).fetchall()}
        values={}
        peak=1.
        fees=draw=turn=0.
        path=[]
        for i in range(first,len(days)):
            values={k:v*(1+bars[i,k]) for k,v in values.items()}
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
        years=(date.fromisoformat(days[-1])-date.fromisoformat(days[first])).days/365.25
        returns=[x/y-1 for x,y in zip(path,[1.]+path[:-1])]
        metrics=dict(nav=nav,fees=fees,drawdown=draw,turnover=turn/(2*years),
                     volatility=stdev(returns)*252**.5,cagr=nav**(1/years)-1)
        assert max(abs(x-y) for x,y in zip(path,a["path"],strict=True))<1e-10
        assert all(abs(value-a[name])<1e-10 for name,value in metrics.items())
        legs+=1
        marks+=len(path)
assert legs==14
print(legs,"accounts and",marks,"daily marks matched")
