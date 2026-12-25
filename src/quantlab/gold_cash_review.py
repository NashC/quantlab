"""Recompute single-defect cash discrepancies. Neither vendor convention is independent evidence."""
from pathlib import Path
import sys

import duckdb
from quantlab.gold_lab import checked
import json


def investigate(history,snapshot,out):
    out.mkdir(exist_ok=True,mode=0o700)
    path=history/"breadth-v14"
    checked(snapshot/"blockers.parquet",json.loads((snapshot/"manifest.json").read_text())["sha256"]["blockers.parquet"])
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(snapshot/"blockers.parquet")).create_view("blocks")
        db.read_parquet(str(path/"actions.parquet")).create_view("actions")
        db.read_parquet(str(path/"bars-*.parquet")).create_view("bars")
        db.execute("""create table focus as select id,code,isin,session,status,asset_class,
            count(*) as months,countif(member) as member_months,countif(cash5) as cash5_months
            from blocks where defects=1 and liquid and not peer group by all""")
        db.execute("""create table evidence as select f.*, a.i,a.amount,a.receipt from focus f
            left join (select * from actions where kind='cash' and not wrong_unit and events=1
             and amount>0 qualify count(*) over(partition by id,ex_date)=1) a
            on f.id=a.id and f.session=a.ex_date""")
        db.execute("""create table prices as select b.id,b.i,b.px,b.adj from bars b semi join
                   (select id,i from evidence union select id,i-1 from evidence) e using(id,i)""")
        result=db.sql("""with pairs as (select e.*,p.px as prior,b.px as current_px,
               b.adj/p.adj as adjusted,(b.px+amount)/p.px as reinvested,
               b.px/nullif(p.px-amount,0) as discounted from evidence e
               left join prices p on p.id=e.id and p.i=e.i-1 left join prices b on b.id=e.id and b.i=e.i),
            compared as (select *,abs(adjusted-reinvested)*10000 as cash_bp,
                         abs(adjusted-discounted)*10000 as discount_bp from pairs)
            select *,case when i is null then 'check event'
                when prior<=amount or not coalesce(isfinite(cash_bp) and isfinite(discount_bp),false) then 'check marks'
                when discount_bp<=1 and cash_bp>1 then 'discount convention'
                when cash_bp<=1 then 'cash within 1 bp'
                else 'unexplained' end as finding from compared
            order by member_months desc,months desc,id,session""")
        if result.aggregate("sum(months)").fetchone()!=db.sql("select sum(months) from focus").fetchone():
            raise ValueError("Duplicate marks in cash reconstruction")
        result.write_csv(str(out/"cash_review.csv"),header=True)


if __name__=="__main__":
    investigate(*map(Path,sys.argv[1:]))
