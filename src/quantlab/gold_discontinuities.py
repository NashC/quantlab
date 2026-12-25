"""Profile recurrent quote breaks separately from market closures."""
import csv
import json
from pathlib import Path
import sys
import duckdb

from quantlab.gold_calendar_screen import panel
from quantlab.gold_lab import checked
from quantlab.gold_reviewed import PARENT


def profile(history,package,out):
    checked(package/"execution.json",PARENT)
    meta=json.loads((package/"execution.json").read_text())
    out.mkdir(mode=0o700,exist_ok=True)
    with duckdb.connect(config={"threads":2,"memory_limit":"1500MB"}) as db, (
            out/"discontinuities.csv").open("w") as f:
        w=csv.writer(f)
        w.writerow("market day neighboring_listings missing zero_volume broken_sequence traded".split())
        for market,scope in meta["markets"].items():
            db.read_parquet(str(panel(history,market)/"bars-*.parquet"),union_by_name=True).create_view("bars",replace=True)
            # Two adjacent traded sessions bound a one-session hole. An existing
            # traded quote with status 3 needs an upstream sequence review.
            rows=db.sql("""with s as (
                select id,i,status,volume,px>0 and volume>0 and isfinite(px*volume) and not recovered as valid
                from bars),
                paired as (
                 select i, count(*) filter(where valid) traded,
                 count(*) filter(where valid and status=3 and prev_valid and prev_idx=i-1) broken
                 from (select *,lag(valid) over(partition by id order by i) prev_valid,lag(i) over(partition by id order by i) prev_idx from s)
                 group by i),
                neighbors as (
                 select a.i+1 i,count(*) n,count(*) filter(where b.id is null) absent,
                        count(*) filter(where b.volume=0) untraded
                 from s a join s c on c.id=a.id and c.i=a.i+2
                 left join s b on b.id=a.id and b.i=a.i+1
                 where a.valid and c.valid group by a.i)
                select i,coalesce(n,0),coalesce(absent,0),coalesce(untraded,0),
                       coalesce(broken,0),coalesce(traded,0)
                from neighbors full join paired using(i) order by i""").fetchall()
            for i,n,missing,zero,sequence,traded in rows:
                if max(missing,zero,sequence)>=2:
                    w.writerow([market,scope["days"][i],n,missing,zero,sequence,traded])
            f.flush()


if __name__=="__main__":
    profile(*map(Path,sys.argv[1:]))
