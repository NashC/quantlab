"""Screen historical listing gaps without granting membership from a directory."""
from collections import Counter
import json
from pathlib import Path
import sys

import duckdb

from quantlab.breadth_inventory import verify_sources
from quantlab.gold_lab import checked
from quantlab.gold_silver import PARENT
from quantlab.historian import require


def screen(root, wide, output):
    pilot = wide/"breadth84/final.json"
    verify_sources(wide, pilot)
    checked(root/"execution.json", PARENT)
    meta = json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet", meta["signals"])
    grouped = {}
    for idx, m, asset, unit, date, cap in json.loads(pilot.read_bytes())["one_short"]:
        grouped.setdefault((m,asset,unit,date,cap), []).append(idx)
    pairs = wide/"breadth84/breadth-v26/JSE/pairs.parquet"
    checked(pairs,"c59ccbfa5e6c3feef2e10cb0e25700ec134503723f69f1a08a0e7898048c4647")
    results = []
    with duckdb.connect() as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("g")
        for (m,asset,unit,date,cap), indices in grouped.items():
            day = meta["markets"][m]["days"].index(date)
            require(day >= 252 and date <= "2020-12-31", "Invalid window")
            directory, = pilot.parent.glob(f"breadth-v*/{m}/directory.csv")
            raw = wide/"history77"/directory.parent.parent.name/m
            db.read_csv(str(directory), all_varchar=True).create_view("d", replace=True)
            db.read_parquet(str(raw/"bars-*.parquet"), union_by_name=True).create_view("b",replace=True)
            records = db.execute("""
                with pool as (select id::bigint id,identity_status from d
                    where venue=? and asset_class=? and currency=?),
                known as (select id,isin_lines,cash_flag from g where market=? and asset_class=?
                    and currency=? and k=?),
                lagged as (select id,count(*) n,count(distinct i) sessions,
                    countif(status=9 and not recovered and isfinite(ret) and ret > -1
                      and isfinite(px) and px>0 and adj>0 and isfinite(adj)
                      and volume>0 and isfinite(volume*px)) as n_valid
                    from b where i>=? and i<? group by id)
                select id,case when isin_lines=1 and cash_flag='' then 'selected pool'
                    when isin_lines is not null then 'identity or cash filter'
                    when identity_status!='directory_only' then 'identity review'
                    when n is null then 'no lagged bars'
                    when n!=sessions then 'duplicates'
                    when n_valid!=252 then 'short or invalid history'
                    else 'verify membership' end as reason
                from pool left join known using(id) left join lagged using(id) order by id
                """,[m,asset,unit,m,asset,unit,day,day-252,day]).fetchall()
            counts = Counter(reason for _,reason in records)
            require(len(set(k for k,_ in records)) == len(records) and
                    counts["selected pool"] == cap-1, "Unreconciled scope")
            conflicts = []
            if m == "JSE":
                candidates = {k for k,reason in records if reason == "verify membership"}
                for left,right,k in db.read_parquet(str(pairs)).select("left_id,right_id,k").fetchall():
                    if k == day and candidates.intersection((left,right)):
                        conflicts.append([left,right])
            results.append(dict(indices=indices, market=m, date=date, counts=counts,
                                asset=asset, currency=unit, cap=cap, paired_ids=sorted(conflicts),
                                review=[k for k,reason in records if reason=="verify membership"]))
            print(indices, m, date, counts)
    with output.open("x") as stream:
        json.dump(dict(results=results, promotions=0),stream,sort_keys=True)


if __name__ == "__main__":
    screen(*map(Path,sys.argv[1:]))
