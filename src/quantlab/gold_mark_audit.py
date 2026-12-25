"""Offline mark diagnostics. Never write a Lab execution package or change grades."""
import csv
import json
from collections import Counter
from pathlib import Path
import sys

import duckdb

from quantlab.gold_lab import checked, fingerprint
from quantlab.gold_universe import PANELS

# Status 10 alone is insufficient. Require both dividend conventions to
# reconcile independently, an exact previous traded mark and one dated action.
SQL = """
select b.id,b.i,b.px,(b.px+d.amount)/a.px-1 as ret,a.px as prior_px,
       d.amount,d.receipt,d.ex_date,b.adj/a.adj-1 as vendor_return
from candidates b join bars a on a.id=b.id and a.i=b.i-1
join strict_marks s on s.id=a.id and s.i=a.i and s.px=a.px
join actions d on d.id=b.id and d.i=b.i
join sessions t on t.i=b.i and t.day=d.ex_date
anti join excluded x on x.id=b.id and x.i=b.i
anti join strict_marks h on h.id=b.id and h.i=b.i
where b.status=10 and not b.recovered and not b.unmatched
and a.status=9 and not a.recovered and a.adj>0 and isfinite(a.adj)
and b.volume>0 and b.px>0 and isfinite(b.volume*b.px)
and b.adj>0 and isfinite(b.adj) and b.ret> -1 and isfinite(b.ret)
and d.events=1 and d.kind='cash' and not d.wrong_unit
and d.amount>0 and d.amount<a.px
and abs(b.adj/a.adj-b.px/(a.px-d.amount))<=0.0001
and abs(b.ret-((b.px+d.amount)/a.px-1))<1e-10
qualify count(*) over(partition by b.id,b.i)=1
"""


def audit(history, package, baseline, out):
    stamp = fingerprint(package/"execution.json")
    meta = json.loads((package/"execution.json").read_text())
    checked(package/"gold.parquet", meta["signals"])
    versions = {m:v for v,names in PANELS.items() for m in names.split()} | {"US":14}
    with baseline.open() as f:
        trials = list(csv.DictReader(f))
    if {r["snapshot"] for r in trials} != {stamp}:
        raise ValueError("Wrong baseline")
    with duckdb.connect(config={"threads":2,"memory_limit":"1600MB"}) as db, (
            out/"mark_audit.csv").open("w") as f:
        writer = csv.writer(f)
        writer.writerow("market id code day reason hits sensitivity".split())
        db.read_parquet(str(package/"gold.parquet")).create_view("gold")
        db.read_csv(str(history/"breadth-v28/CASH_EVENT_REVIEW.csv"),header=True).create_view("flags")
        db.read_csv(str(out/"issuer_checks.csv"),header=True).create_view("issuer")
        for market, scope in meta["markets"].items():
            folder = history/f"breadth-v{versions[market]}"
            if market!="US":
                folder /= market
            days = scope["days"]
            if max(days)>"2020-12-31":
                raise ValueError("Outside discovery")
            checked(package/(market+".parquet"),scope["sha256"])
            for name,path in [("strict_marks",package/(market+".parquet")),
                              ("bars",folder/"bars-*.parquet"),("raw_actions",folder/"actions.parquet")]:
                db.read_parquet(str(path),union_by_name=True).create_view(name,replace=True)
            db.execute("create or replace temp table sessions as select ordinality-1 i, cast(d as date) as day from unnest(?) with ordinality u(d,ordinality)",[days])
            db.execute("""create or replace temp table excluded as
                select id,i from flags where market=?
                union select id,i from issuer join sessions on day=session
                where ?='US' and result!='amount matched'""",[market,market])
            # GBTC distributed Bitcoin Gold rights on this record date.
            # SEC accession 0001193125-19-326175, exhibit 99.1.
            if market=="US":
                db.execute("""insert into excluded select distinct id,i from gold cross join sessions
                    where market='US' and code='GBTC' and day=date '2017-12-04'""")
            db.execute("""create or replace temp table candidates as select * from bars
                semi join (select id from gold where market=?) using(id) where status=10""",[market])
            db.execute("""create or replace temp table actions as select * from raw_actions
                qualify count(*) over(partition by id,i)=1""")
            db.execute("create or replace temp table additions as "+SQL)
            if market==next(iter(meta["markets"])):
                db.execute("create temp table overlay as select cast(null as varchar) market,* from additions limit 0")
            db.execute("insert into overlay select ?,* from additions",[market])
            hits = Counter((int(r["id"]),days.index(r["day"]),r["code"]) for r in trials
                           if r["market"]==market and r["status"]=="mark")
            db.execute("create or replace temp table need(id bigint,i integer,code varchar,hits integer)")
            if hits:
                db.executemany("insert into need values (?,?,?,?)",[(*k,n) for k,n in hits.items()])
            rows = db.sql("""select n.id,n.code,n.i,case when b.id is null then 'absent'
                when b.volume=0 then 'zero volume' when b.recovered then 'recovered'
                else 'status '||b.status end,n.hits,a.id is not null from need n
                left join bars b using(id,i) left join additions a using(id,i) order by n.id,n.i""").fetchall()
            if len(rows)!=len(hits):
                raise ValueError("Ambiguous mark")
            for key,code,i,reason,n,added in rows:
                writer.writerow([market,key,code,days[i],reason,n,added])
            print(market,len(rows),db.sql("select count(*) from additions").fetchone()[0],flush=True)
        db.sql("select * from overlay order by market,id,i").write_parquet(str(out/"sensitivity.parquet"))
        (out/"sensitivity.json").write_text(json.dumps(dict(parent=stamp,issuer=fingerprint(out/"issuer_checks.csv"),
            sha256=fingerprint(out/"sensitivity.parquet"))))


if __name__=="__main__":
    audit(*map(Path,sys.argv[1:]))
