"""Batch evidence for missing held prices and the fixed quarterly execution grid."""
import json
from collections import Counter
from pathlib import Path

import duckdb

from hashlib import sha256

from quantlab.gold_lab import checked, fingerprint
from quantlab.gold_monthly_coverage import build_paths
from quantlab.gold_mark_audit import SQL
from quantlab.gold_reviewed import PARENT
from quantlab.historian import require


RAW_DIGEST="dec26282ccf530d06c518a5207f4858179da26104020e76a612d6960e8b3ff0a"


def raw_files(db,history):
    files=[history/"breadth-v28/CASH_EVENT_REVIEW.csv"]
    for market,version in db.sql("select distinct market,vintage from gold").fetchall():
        folder=history/f"breadth-v{version}"
        if market!="US":
            folder/=market
        files.extend([*folder.glob("bars-*.parquet"),folder/"actions.parquet"])
    hashes={str(f.relative_to(history)):fingerprint(f) for f in files}
    require(sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()==RAW_DIGEST,
            "Unexpected raw archive. Use the verified release.")
    return files


def compare(db,actual,expected):
    # Table names are internal constants. Compare multisets, including duplicate records.
    require(not db.sql(f"""(from {actual} except all from {expected})
              union all (from {expected} except all from {actual}) limit 1""").fetchone(),
            "Coverage rows differ from the strict tape")


def reconcile(root,history,out,*,collect=None):
    checked(root/"execution.json",PARENT)
    meta=json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    coverage=json.loads((out/"coverage.json").read_bytes())
    require(coverage["release"]==PARENT,"Wrong coverage release")
    monthly=Counter()
    grid=Counter()
    markets={}
    with duckdb.connect(config={"threads":2,"memory_limit":"1400MB"}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        raw_files(db,history)
        db.read_csv(str(history/"breadth-v28/CASH_EVENT_REVIEW.csv"),header=True).create_view("flags")
        for m,scope in meta["markets"].items():
            days=scope["days"]
            (version,),=db.execute("select distinct vintage from gold where market=?",[m]).fetchall()
            folder=history/f"breadth-v{version}"
            if m!="US":
                folder/=m
            checked(root/(m+".parquet"),scope["sha256"])
            for name,path in [("strict_marks",root/(m+".parquet")),("saved_gaps",out/(m+"-gaps.parquet")),("saved_paths",out/(m+"-paths.parquet")),
                              ("raw",folder/"bars-*.parquet"),("raw_actions",folder/"actions.parquet")]:
                db.read_parquet(str(path),union_by_name=True).create_view(name,replace=True)
            db.execute("create or replace temp view tape as select * from strict_marks")
            build_paths(db,m,scope)
            compare(db,"saved_gaps","gaps")
            db.execute("create or replace temp table projected as select id,k,asset_class,currency,fill,result,gaps from paths")
            compare(db,"saved_paths","projected")
            actual=dict(db.sql("select result,count(*) from paths group by result").fetchall())
            require(actual==coverage["markets"][m]["primary"],"Coverage totals changed")
            db.execute("create or replace temp table sessions as select ordinality-1 i, cast(d as date) as day from unnest(?) with ordinality u(d,ordinality)",[days])
            db.execute("create or replace temp table excluded as select id,i from flags where market=?",[m])
            # Scan every scheduled selection, including quarters after a first failure.
            starts=[k for k,d in enumerate(days) if d[:4]=='2020' and d[:7]!=days[k-1][:7]
                    and d[5:7] in ('01','04','07','10')]
            require(len(starts)==4,"Incomplete discovery year")
            db.execute("create or replace temp table periods as select unnest(?) k,unnest(?) stop",
                       [starts,starts[1:]+[len(days)-1]])
            db.execute("""create or replace temp table ranked as
                with named as (select asset_class,currency,k,stop,id,
                  row_number() over(partition by asset_class,currency,k order by momentum_63 desc,id) mom,
                  row_number() over(partition by asset_class,currency,k order by volatility_63,id) vol
                  from gold join periods using(k) where market=? and cash_flag='' and isin_lines=1)
                select * from named where mom<=3 or vol<=3""",[m])
            db.execute("""create or replace temp table selected as
               select *,case when i=k then 'entry' when i>last_i then 'ended' when i=stop then 'boundary' else 'holding' end as role
               from (select *,unnest(range(k,stop+1)) i from ranked left join ends using(id)) anti join strict_marks using(id,i)""")
            db.execute("""create or replace temp table need as
               select id,i from gaps union select id,i from selected""")
            db.execute("""create or replace temp table bars as select * from raw semi join
               (select id,i from need union select id,i-1 from need) using(id,i)""")
            db.execute("""create or replace temp table candidates as select * from bars where status=10 and (id,i) in (select id,i from need) qualify count(*) over(partition by id,i)=1""")
            db.execute("""create or replace temp table actions as select * from raw_actions
                         qualify count(*) over(partition by id,i)=1""")
            db.execute("create or replace temp table consistent as "+SQL)
            db.execute("""create or replace temp table review as
               select n.id,n.i,case when count(b.id)=0 then 'absent'
                 when count(b.id)>1 then 'duplicate' when bool_or(b.recovered) then 'recovered'
                 when min(b.volume)<=0 then 'no volume'
                 when count(c.id)>0 then 'cash arithmetic matched'
                 when min(b.status)=10 then 'cash review'
                 else 'status '||coalesce(min(b.status)::varchar,'unknown') end as cause
               from need n left join bars b using(id,i) left join consistent c using(id,i) group by n.id,n.i""")
            # Arithmetic is diagnostic. It does not establish source independence or execution rights.
            db.execute("""create or replace temp table evidence as
                 select r.*,s.day from review r join sessions s using(i)""")
            require(db.sql("select count(*) from need").fetchone()==db.sql("select count(*) from evidence").fetchone(),
                    "Evidence calendar mismatch")
            db.sql("select * from evidence order by id,i").write_parquet(str(out/(m+"-review.parquet")))
            held=dict(db.sql("""select cause,count(*) from gaps join evidence using(id,i)
                             where role='holding' group by cause""").fetchall())
            require(sum(held.values())==coverage["markets"][m]["occurrences"].get("holding",0),"Missing cases")
            monthly.update(held)
            quarterly=dict(db.sql("""select cause,count(distinct (id,i)) from selected join evidence using(id,i)
                               where role='holding' group by cause""").fetchall())
            grid.update(quarterly)
            batches=db.sql("""select day,count(*) as n from gaps join evidence using(id,i)
                where role='holding' and cause='absent' group by day having count(*)>=5
                order by n desc,day""").fetchall()
            candidates=db.sql("""select count(*) from (select id,k from gaps join evidence using(id,i)
                  group by id,k having bool_and(role='holding' and cause='cash arithmetic matched'))""").fetchone()[0]
            if collect is not None:
                collect(db,m,scope)
            markets[m]=dict(monthly_held=held,quarterly_held=quarterly,cash_only_paths=candidates,
                            clustered_absences=[[str(day),n] for day,n in batches])
        raw_files(db,history)
    report=dict(release=PARENT,raw_digest=RAW_DIGEST,monthly_held=dict(monthly),quarterly_held=dict(grid),markets=markets,
                authorized=False,promotions=0)
    (out/"reconciliation.json").write_text(json.dumps(report,sort_keys=True))
    print(monthly,grid)


if __name__=="__main__":
    import sys
    reconcile(*map(Path,sys.argv[1:]))
