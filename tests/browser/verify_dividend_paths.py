"""Independently compound each repaired month from physical raw bars and dated actions."""
from pathlib import Path
import json,sys
import duckdb

root,history,report=map(Path,sys.argv[1:])
meta=json.loads((root/"execution.json").read_bytes())
with duckdb.connect(config={"threads":2}) as db:
    for m,rows in json.loads(report.read_bytes())["paths"].items():
        days=meta["markets"][m]["days"]
        folder=history/("breadth-v14" if m=="US" else "breadth-v18/TO")
        db.read_parquet(str(folder/"bars-*.parquet")).create_view("bars",replace=True)
        db.read_parquet(str(history/"canonical-v3/actions.parquet" if m=="US" else folder/"all_actions.parquet")).create_view("actions",replace=True)
        db.read_parquet(str(root/(m+".parquet"))).create_view("tape",replace=True)
        valid=[r for r in rows if r["wealth"] is not None]
        db.execute("create or replace temp table paths(id bigint,l int,h int,wealth double,payments int)")
        db.executemany("insert into paths values (?,?,?,?,?)",
                       [(r["id"],days.index(r["start"]),days.index(r["stop"]),r["wealth"],len(r["payments"])) for r in valid])
        differences=db.execute("""with cal as (select d::date ex_date,ordinality-1 i from unnest(?) with ordinality u(d)),
            session as (select *,unnest(range(l+1,h+1)) i from paths),
            daily as (select s.*,t.ret,case when t.id is null then (q.px+a.amount)/p.px else 1+t.ret end factor
             from session s join cal using(i) left join tape t using(id,i)
             left join bars q on q.id=s.id and q.i=s.i
             left join bars p on p.id=s.id and p.i=s.i-1
             left join actions a on a.id=s.id and a.ex_date=cal.ex_date and a.kind='cash')
            select id,l from daily group by id,l,h,wealth,payments having count(factor)!=h-l
              or count(*)!=h-l or countif(ret is null)!=payments or abs(product(factor)-wealth)>1e-10""",[days]).fetchall()
        assert not differences,differences[:3]
        print(m,len(valid),"matched")
