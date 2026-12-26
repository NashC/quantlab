"""Build a separate, non-Gold execution candidate package for peer-held US signals."""
import json
from hashlib import sha256
from pathlib import Path

import duckdb

from quantlab.gold_lab import checked, fingerprint
from quantlab.gold_reviewed import PARENT
from quantlab.historian import require

RATINGS="e8af04c18f60898ec418d8dab1cf19e9f293ddc819c1ed7dbc0118ec823b8878"
DIRECTORY="d5f6d77876571eea3e3c1f1125bf3b4d2c9887d972d4d122fc1b284d7e275ea0"


def stage(root, archive, out):
    checked(root/"execution.json",PARENT)
    meta=json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    checked(archive/"ratings.parquet",RATINGS)
    checked(archive/"directory.csv",DIRECTORY)
    bars=sorted(archive.glob("bars-*.parquet"))
    hashes={f.name:fingerprint(f) for f in bars}
    require(sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()==
            "2327cfb99f589cdb734324d370c24b3a0bb2f8f4c61e2314a53e5b183ba83124",
            "Changed or incomplete archive")
    days=meta["markets"]["US"]["days"]
    out.mkdir(mode=0o700,exist_ok=False)
    with duckdb.connect(config={"threads":2,"memory_limit":"1250MB"}) as db:
        db.read_parquet(str(archive/"ratings.parquet")).create_view("ratings")
        db.read_csv(str(archive/"directory.csv"),all_varchar=True).create_view("directory")
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        db.read_parquet([str(f) for f in bars]).create_view("bars")
        db.execute("""create temp table pending as
            select r.id,r.k,r.fill::date as fill,d.asset_class,d.currency,d.isin
            from ratings r join directory d on r.id=d.id::bigint and r.asset_class=d.asset_class
            where grade='Silver' and r.reason='peer' and exact and identity_ok and clean and traded and liquid
              and year(r.fill) between 2011 and 2020 and length(d.isin)=12 and d.currency='USD'""")
        for k,day in db.sql("select distinct k,fill from pending").fetchall():
            require(252<=k<len(days) and str(day)==days[k],"Mismatched date")
        db.execute("""create temp table strict as select id,i,px,ret from bars semi join pending using(id)
             where status=9 and not recovered and isfinite(ret) and ret> -1
               and isfinite(px) and px>0 and adj>0 and isfinite(adj)
               and volume>0 and isfinite(px*volume)""")
        require(db.sql("select count(*)=count(distinct(id,i)) and min(i)>=0 and max(i)<"+str(len(days))+" from strict").fetchone()[0],
                "Ambiguous or out-of-range observations")
        db.execute("""create temp table candidates as
          with history as (select id,i+1 as k,min(i) over w as first_i,
              exp(sum(ln(1+ret)) over w63)-1 as momentum_63,
              stddev_samp(ret) over w63*sqrt(252) as volatility_63
              from strict window w as(partition by id order by i rows 251 preceding),
              w63 as(partition by id order by i rows 62 preceding))
          select p.*,h.momentum_63,h.volatility_63 from pending p join history h using(id,k)
          where first_i=p.k-252""")
        n,ids,unique=db.sql("select count(*),count(distinct id),count(distinct(id,k)) from candidates").fetchone()
        require(n>0 and n==unique and not db.sql("select count(*) from candidates join gold using(id,k) where market='US'").fetchone()[0],
                "Overlapping or ambiguous listing-month")
        for name,query in [("pending","select * from candidates order by id,k"),
                           ("prices","select * from strict semi join candidates using(id) order by id,i")]:
            db.sql(query).write_parquet(str(out/(name+".parquet")),compression="zstd")
        result=dict(parent=PARENT,classification="Silver peer review",authorized=False,
                    months=n,listings=ids,source=hashes,ratings=RATINGS,directory=DIRECTORY,
                    outputs={f.name:fingerprint(f) for f in out.glob("*.parquet")})
        require(all(fingerprint(f)==hashes[f.name] for f in bars),"Archive changed while reading")
        (out/"candidate.json").write_text(json.dumps(result,sort_keys=True))
        print(n,ids,"candidate months and listings")


if __name__=="__main__":
    import sys
    stage(*map(Path,sys.argv[1:]))
