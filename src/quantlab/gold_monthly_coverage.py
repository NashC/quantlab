"""Monthly retrospective path coverage. No change to ranks, tapes or authorizations."""
from collections import Counter
import json
from pathlib import Path

import duckdb

from quantlab.gold_lab import checked
from quantlab.gold_reviewed import PARENT
from quantlab.historian import require


def periods(days):
    require(days and days[-1]<="2020-12-31" and all(a<b for a,b in zip(days,days[1:])),
            "Invalid calendar")
    starts=[i for i in range(1,len(days)) if days[i][:7]!=days[i-1][:7] and days[i]>="2011-01-01"]
    expected=[f"{y}-{m:02}" for y in range(2011,2021) for m in range(1,13)]
    require([days[i][:7] for i in starts]==expected,"Missing calendar month")
    return [(k,end,days[k],days[k-1]) for k,end in zip(starts,starts[1:]+[len(days)-1],strict=True)]


def build_paths(db,market,scope):
    days=scope["days"]
    db.execute("create or replace temp table months(k int,stop int,day date,prior_day date)")
    db.executemany("insert into months values (?,?,?,?)",periods(days))
    db.execute("create or replace temp table ends as select unnest(?)::bigint id,unnest(?) as last_i",
               [list(map(int,scope["last"])),list(scope["last"].values())])
    db.execute("""create or replace temp table universe as
        select g.id,g.k,g.asset_class,g.currency,g.fill,g.signal,m.stop,e.last_i,m.day,m.prior_day
        from gold g left join months m using(k) left join ends e using(id)
        where market=? and cash_flag='' and isin_lines=1 and length(isin)=12""",[market])
    require(db.sql("""select count(*)=count(distinct(id,k)) and
        countif(day is null or day is distinct from fill or signal is distinct from prior_day)=0
        from universe""").fetchone()[0],"Mismatched signal calendar")
    db.execute("""create or replace temp table gaps as
       select id,k,i,case when i=k then 'entry'
         when i>last_i then 'ended'
         when i=stop then 'boundary' else 'holding' end as role
       from (select id,k,stop,last_i,unnest(range(k,stop+1)) as i from universe)
       anti join tape using(id,i)""")
    db.execute("""create or replace temp table paths as
      select u.*,coalesce(first_gap,'complete') as result,coalesce(n,0) as gaps
      from universe u left join (select id,k,arg_min(role,i) as first_gap,count(*) as n
          from gaps group by id,k) using(id,k)""")


def inventory(root,out):
    checked(root/"execution.json",PARENT)
    meta=json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    out.mkdir(mode=0o700,exist_ok=False)
    markets={}
    totals=Counter()
    with duckdb.connect(config={"threads":2,"memory_limit":"1300MB"}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        for market,scope in meta["markets"].items():
            tape=root/(market+".parquet")
            checked(tape,scope["sha256"])
            db.read_parquet(str(tape)).create_view("tape",replace=True)
            build_paths(db,market,scope)
            counts=dict(db.sql("select result,count(*) from paths group by result").fetchall())
            totals.update(counts)
            markets[market]=dict(primary=counts,
                occurrences=dict(db.sql("select role,count(*) from gaps group by role").fetchall()),
                unique_gaps=db.sql("select count(distinct(id,i)) from gaps").fetchone()[0])
            for name,sql in [("gaps","select * from gaps order by id,k,i"),
                             ("paths","select id,k,asset_class,currency,fill,result,gaps from paths order by id,k")]:
                db.sql(sql).write_parquet(str(out/f"{market}-{name}.parquet"),compression="zstd")
    report=dict(release=PARENT,markets=markets,primary=dict(totals),observed=sum(totals.values()),
                authorized=False)
    (out/"coverage.json").write_text(json.dumps(report,sort_keys=True))
    print(dict(totals),report["observed"])


if __name__=="__main__":
    import sys
    inventory(*map(Path,sys.argv[1:]))
