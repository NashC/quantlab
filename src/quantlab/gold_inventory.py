"""Dated Gold inventory and retrospective fill checks. Never feed fill status into ranks."""
import json
from functools import lru_cache
from pathlib import Path
from time import perf_counter

import duckdb

from quantlab.gold_lab import checked
from quantlab.gold_quarter_lab import PARENT
from quantlab.historian import require


@lru_cache(maxsize=64)
def _scan(root, release, market, digest, days, last):
    # Files are checked before every cache lookup. Only aggregate statistics are cached.
    require(days and days[-1] <= "2020-12-31" and all(a<b for a,b in zip(days,days[1:])),
            "Invalid trading calendar")
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("signals")
        db.read_parquet(str(root/(market+".parquet"))).create_view("prices")
        db.execute("create temp table g as select * from signals where market=?", [market])
        db.execute("create temp table calendar as select unnest(?) as day", [days])
        db.execute("""create temp table checks as
          with cal as (select rowid as k,day,lag(day) over(order by rowid) as prior_day from calendar),
          fills as (select id,i,count(*) as hits,bool_and(px>0 and isfinite(px)) as valid
                    from prices where i in (select distinct k from g) group by id,i)
          select g.*,strftime(fill,'%Y-%m') as month,
            case when day is null or prior_day is null or fill is distinct from cast(day as date)
              or signal is distinct from cast(prior_day as date) or fill>'2020-12-31'
              or fill<'2011-01-01' then 'calendar'
             when cash_flag is distinct from '' then 'cash'
             when length(coalesce(trim(isin),''))<>12 then 'identity'
             when isin_lines is distinct from 1 then 'multiple'
             else 'eligible' end as status,
            case when hits is null then 'missing' when hits>1 then 'duplicate'
                 when valid is not true then 'invalid' else 'priced' end as execution
          from g left join cal using(k) left join fills f on g.id=f.id and g.k=f.i""")
        n,distinct = db.sql("select count(*),count(distinct (id,month)) from checks").fetchone()
        require(n==distinct and n>0,"Ambiguous or empty signal history")
        cursor=db.execute("""select asset_class as asset,currency,month,count(*) as observed,
          countif(status='eligible') as eligible,countif(status='cash') as cash,
          countif(status='identity') as identity,countif(status='multiple') as multiple,
          countif(status='calendar') as calendar_errors,
          countif(status='eligible' and volatility_63=0) as flat,
          countif(status='eligible' and execution='priced') as priced,
          countif(status='eligible' and execution='missing') as missing,
          countif(status='eligible' and execution='duplicate') as duplicates,
          countif(status='eligible' and execution='invalid') as invalid
          from checks group by all order by 1,2,3""")
        columns=[c[0] for c in cursor.description]
        months=[dict(zip(columns,row)) for row in cursor.fetchall()]
        if last:
            from quantlab.gold_monthly_coverage import build_paths
            db.execute("create temp view gold as select * from g")
            db.execute("create temp view tape as select * from prices")
            build_paths(db,market,dict(days=days,last=dict(last)))
            paths={(a,c,m):dict(complete=n,holding=h,boundary=b,ended=e,entry=g)
                   for a,c,m,n,h,b,e,g in db.sql("""select asset_class,currency,strftime(fill,'%Y-%m'),
                     countif(result='complete'),countif(result='holding'),countif(result='boundary'),
                     countif(result='ended'),countif(result='entry') from paths group by all""").fetchall()}
            for month in months:
                row=paths.get((month["asset"],month["currency"],month["month"]),
                              dict(complete=0,holding=0,boundary=0,ended=0,entry=0))
                require(sum(row.values())==month["eligible"] and
                        row["entry"]==month["eligible"]-month["priced"],"Path mismatch")
                month.update(row)
        scopes=db.sql("""select asset_class,currency,count(distinct id),
               count(distinct id) filter(where status='eligible'),min(month),max(month)
               from checks group by all order by 1,2""").fetchall()
        listings,eligible=db.sql("""select count(distinct id),count(distinct id)
                         filter(where status='eligible') from checks""").fetchone()
    for m in months:
        require(m["observed"]==sum(m[k] for k in ("eligible","cash","identity","multiple","calendar_errors"))
                and m["eligible"]==m["priced"]+m["missing"]+m["invalid"]+m["duplicates"],"Non-reconciling coverage")
    return json.dumps(dict(market=market,listings=listings,eligible_listings=eligible,
                           scopes=scopes,months=months,source=digest))


def inventory(root):
    start=perf_counter()
    root=Path(root)
    from hashlib import sha256
    raw=(root/"execution.json").read_bytes()
    require(sha256(raw).hexdigest()==PARENT,"Unexpected execution release")
    meta=json.loads(raw)
    checked(root/"gold.parquet",meta["signals"])
    markets=[]
    absent=[]
    for market,scope in sorted(meta["markets"].items()):
        tape=root/(market+".parquet")
        if not tape.exists():
            absent.append(market)
            continue
        checked(tape,scope["sha256"])
        markets.append(json.loads(_scan(root,PARENT,market,scope["sha256"],tuple(scope["days"]),tuple(scope.get("last",{}).items()))))
    rows=[m for r in markets for m in r["months"]]
    totals={k:sum(m[k] for m in rows) for k in
            ("observed","eligible","cash","identity","multiple","calendar_errors","flat","priced","missing","invalid","duplicates")}
    if rows and all("complete" in row for row in rows):
        totals.update({k:sum(row[k] for row in rows) for k in ("complete","holding","boundary","ended","entry")})
    for k in ("listings","eligible_listings"):
        totals[k]=sum(r[k] for r in markets)
    return dict(release=PARENT,markets=markets,absent=absent,totals=totals,
                seconds=perf_counter()-start,automatic_repairs=0)


if __name__=="__main__":
    import sys
    print(json.dumps(inventory(sys.argv[1]),allow_nan=False))
