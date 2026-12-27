"""Observed endpoint returns only. Never invent interim NAVs, fills or cash."""
import json
import sys
from collections import Counter
from math import prod,isfinite
from pathlib import Path

import duckdb

from quantlab.gold_holding_batch import raw_files
from quantlab.gold_lab import checked
from quantlab.gold_return_repair import ACTIONS
from quantlab.gold_reviewed import PARENT
from quantlab.historian import require


def intervals(db, days):
    require(days and days[-1]<="2020-12-31" and all(a<b for a,b in zip(days,days[1:])),
            "Invalid discovery calendar")
    db.execute("""create or replace temp table days as
        select ordinality-1 i, d::date as day from unnest(?) with ordinality t(d,ordinality)""",[days])
    # A gap is bracketed by a strict trade and a positive-volume resumption.
    # Require the following return to agree as well. Never chain uncertain endpoints.
    db.execute("""create or replace temp table spans as
        with unique_raw as (select *,count(*) over(partition by id,i) n from raw),
        resume as (select b.id,b.i,b.px,b.adj,b.status,
            (select max(t.i) from tape t where t.id=b.id and t.i<b.i) j
            from unique_raw b join tape c on c.id=b.id and c.i=b.i+1
            join unique_raw u on u.id=c.id and u.i=c.i and c.px=u.px and u.n=1
            anti join tape seen on seen.id=b.id and seen.i=b.i
            where b.status in (2,3) and b.n=1 and b.volume>0 and b.px>0 and b.adj>0
              and isfinite(b.px*b.volume*b.adj) and not b.unmatched and not b.recovered
              and abs(c.px/b.px-1-c.ret)<1e-10 and abs(c.px/b.px-u.adj/b.adj)<=0.0001),
        endpoints as (select b.id,b.j,b.i,b.status,a.px,a.adj,b.px/a.px-1 as change
            from resume b join tape t on t.id=b.id and t.i=b.j
            join unique_raw a on a.id=b.id and a.i=b.j and a.n=1 and a.px=t.px
            join days d on d.i=b.j join days e on e.i=b.i+1
            anti join actions x on x.id=b.id and (x.ex_date is null or
              (x.ex_date::date>d.day and x.ex_date::date<=e.day))
            where b.i>b.j+1 and abs(b.px/a.px-b.adj/a.adj)<=0.0001 and e.day<='2020-12-31')
        select a.id,a.j,a.i,a.change,
          case when count(b.i)=0 and a.status=3 then 'absent'
            when a.status=2 and count(b.i)=a.i-a.j-1 and count(distinct b.i)=a.i-a.j-1 and bool_and((b.n=1 and b.volume=0
              and b.px=a.px and b.adj=a.adj and not b.recovered and not b.unmatched) is true)
              then 'flat zero volume' end as route
        from endpoints a left join unique_raw b on a.id=b.id and b.i>a.j and b.i<a.i
        group by a.id,a.j,a.i,a.change,a.status having route is not null""")
    db.execute("""create or replace temp table covered as
        select id,j,i as resume,route,change,unnest(range(j+1,i+1)) i from spans""")
    require(not db.sql("select id,i from covered group by id,i having count(*)>1 limit 1").fetchone(),
            "Overlapping intervals")


def monthly(db, market, days):
    intervals(db, days)
    db.execute("""create or replace temp table periods as
        with starts as (select min(i) k from days where year(day)>=2011 group by date_trunc('month',day))
        select k,lead(k,1,(select max(i) from days)) over(order by k) stop from starts""")
    candidates = db.execute("""with holes as (
            select id,k,stop,unnest(range(k,stop+1)) i
            from gold join periods using(k) where market=? and cash_flag='' and isin_lines=1),
        blocked as (from holes anti join tape using(id,i))
        select b.id,b.k,b.stop,case when count(distinct route)>1 then 'mixed' else min(route) end,
          count(distinct resume),max(resume-j-1)
        from blocked b left join covered c using(id,i)
        group by b.id,b.k,b.stop
        having bool_and((c.j>=b.k and c.resume<b.stop) is true)
        order by b.id,b.k""",[market]).fetchall()


    output=[]
    conflicts=[]
    for key,start,stop,kind,n,longest in candidates:
        # Compound only strict daily returns and observed multi-session ratios.
        # Neither interpolate daily returns nor add a return on the purchase date.
        legs=db.execute("""select i-1 as prior,i,ret from tape where id=? and i>? and i<=?
            union all select j,i,change from spans where id=? and j>=? and i<?
            order by i""",[key,start,stop,key,start,stop]).fetchall()
        cursor=start
        for prior,i,r in legs:
            require(prior==cursor and i>prior and isfinite(r) and r> -1, "Broken chain")
            cursor=i
        require(cursor==stop,"Incomplete interval")
        first,final = db.execute("""select min_by(px,i),max_by(px,i) from tape
            where id=? and i in (?,?) having count(*)=2""",[key,start,stop]).fetchone()
        compounded=prod(1+r for _,_,r in legs)-1
        direct=final/first-1
        if abs(compounded-direct)>1e-10:
            conflicts.append(dict(id=key,fill=days[start],end=days[stop],kind=kind,
                                  compounded=compounded,price_change=direct))
            continue
        output.append(dict(id=key,fill=days[start],end=days[stop],kind=kind,spans=n,
                           longest_gap=longest,period_return=compounded))
    return output,conflicts


def build(root,history,out):
    checked(root/"execution.json",PARENT)
    meta=json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    report = dict(release=PARENT,promotions=0,daily_marks_added=0,markets={})
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        raw_files(db,history)
        for market,version in (("SW",22),("LSE",23)):
            folder=history/f"breadth-v{version}"/market
            scope=meta["markets"][market]
            checked(folder/"all_actions.parquet",ACTIONS[market])
            checked(root/f"{market}.parquet",scope["sha256"])
            for name,path in [("tape",root/f"{market}.parquet"),("raw",folder/"bars-*.parquet"),
                              ("actions",folder/"all_actions.parquet")]:
                db.read_parquet(str(path),union_by_name=True).create_view(name,replace=True)
            rows,conflicts=monthly(db,market,scope["days"])
            spans=db.sql("select id,j,i,change,route from spans order by id,j").fetchall()
            report["markets"][market]=dict(intervals=spans,monthly_candidates=rows,basis_review=conflicts)
            checked(folder/"all_actions.parquet",ACTIONS[market])
            print(market,Counter(s[-1] for s in spans),Counter(r["kind"] for r in rows))
        raw_files(db,history)
    with out.open("x") as f:
        json.dump(report,f,allow_nan=False)


if __name__=="__main__":
    build(*map(Path,sys.argv[1:]))
