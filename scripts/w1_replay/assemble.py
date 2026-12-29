from pathlib import Path
import os, json, duckdb
import pandas as pd
from quantlab.gold_rebuild import scoped

db = duckdb.connect(config={"threads": 2})
root = Path(os.environ["G"])
meta = json.loads((root / "execution.json").read_text())
db.read_parquet(str(root / "gold.parquet")).create_view("original")
frames = []
for m, v in db.sql(
    "select distinct market,vintage from original order by market"
).fetchall():
    days = meta["markets"][m]["days"]
    cal = pd.DataFrame(dict(k=range(len(days)), fill=days, signal=[None] + days[:-1]))
    folder = Path("inputs") / f"breadth-v{v}" / ("" if m == "US" else m)
    db.read_csv(
        str(folder / "directory.csv"), all_varchar=True, header=True
    ).create_view("directory", replace=True)
    db.read_parquet(m + ".parquet").create_view("x", replace=True)
    if m == "US":
        db.read_parquet(str(folder / "ratings.parquet")).create_view(
            "rated", replace=True
        )
        filt = "join rated r on x.id=r.id and x.k=r.k where r.identity_ok and not r.peer and r.liquid"
    else:
        db.read_parquet(str(folder / "pairs.parquet")).create_view(
            "pairs", replace=True
        )
        filt = """where d.identity_status='directory_only' and not exists
  (select 1 from (select left_id id,k from pairs union all select right_id,k from pairs) p
   where p.id=x.id and p.k between x.k-251 and x.k)"""
    db.register("cal", cal)
    db.execute(
        f"""create or replace temp table raw as select x.*,d.code,d.isin,d.asset_class,d.currency,d.population,
 '{m}' market,{v} vintage,c.fill::date fill,c.signal::date as signal,{'r.member' if m=='US' else 'null::boolean'} us_member
 from x join directory d on x.id=d.id::bigint join cal c on x.k=c.k {filt}"""
    )
    extra, lost = db.sql(
        f"""select
 (select count(*) from raw anti join original using(id,k) where old_exact),
 (select count(*) from original anti join raw using(id,k) where market='{m}')"""
    ).fetchone()
    if extra or lost:
        raise ValueError(f"Different historical membership {m} {extra} {lost}")
    frames.append(
        db.sql(
            """select r.*,coalesce(o.cash_flag,case when warned.id is not null then 'prior currency review' else '' end) cash_flag,
 o.id is not null baseline, o.isin_lines original_lines
 from raw r left join original o using(id,k)
 left join (select market,id,min(fill) first_warning from original
            where cash_flag<>'' group by market,id) warned
   on warned.market=r.market and warned.id=r.id and warned.first_warning<=r.signal
 where not r.old_exact or o.id is not null"""
        ).df()
    )
all_rows = pd.concat(frames, ignore_index=True)
db.register("combined", all_rows)
db.sql(scoped("combined")).write_parquet("panel.parquet")
