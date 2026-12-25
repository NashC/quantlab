"""Exploratory signal windows with one reconciled ex-date. Never promote into Gold."""
import json
from pathlib import Path
import sys

import duckdb

from quantlab.gold_calendar_screen import panel
from quantlab.gold_lab import checked
from quantlab.gold_requalify import PANEL_FILES
from quantlab.gold_reviewed import PARENT, TAPE


INPUTS = {
    "US": ("d5f6d77876571eea3e3c1f1125bf3b4d2c9887d972d4d122fc1b284d7e275ea0",
           "e8af04c18f60898ec418d8dab1cf19e9f293ddc819c1ed7dbc0118ec823b8878"),
    "XETRA": ("86b3d6e8255d8942d5b0085298296730957f84888fabe0c3d33c169b469c5479",
              "a52cd5d8e578a82c47163eeaee17422dc9ac50c2d12cd53d8750465d3835a2fe"),
    "LSE": ("40d6d5dc63a50c6b21c70b5ed95a09e2ddba04146f1e9d570d23801951a6eeca",
            "220691396774aaabb27dbedaf561b5ba322bd27a621135281dcc955d08038724"),
    "TO": ("ab58b6d8ad90ea8b6d44b7035d6243eeb023de8ce7f08977cb2b27731f35e5f7",
           "6608f924ca1b6e82d9963fd32904ec692e50954aaa54c11cc8463821334a8d4a"),
}


def build(history, package, review, out):
    checked(package/"execution.json", PARENT)
    meta = json.loads((package/"execution.json").read_text())
    checked(package/"gold.parquet", meta["signals"])
    checked(review/"sensitivity.parquet", TAPE)
    checked(history/"breadth-v28/CASH_WINDOW_REVIEW.csv", PANEL_FILES["../CASH_WINDOW_REVIEW.csv"])
    out.mkdir(exist_ok=True, mode=0o700)
    with duckdb.connect(config={"threads": 2, "memory_limit": "1500MB"}) as db:
        db.read_parquet(str(package/"gold.parquet")).create_view("gold")
        db.read_parquet(str(review/"sensitivity.parquet")).create_view("cash")
        db.read_csv(str(history/"breadth-v28/CASH_WINDOW_REVIEW.csv"), header=True).create_view("holds")
        for m in ("TO", "XETRA", "LSE", "US"):
            root = panel(history, m)
            checked(root/"directory.csv", INPUTS[m][0])
            checked(root/("ratings.parquet" if m == "US" else "signals.parquet"), INPUTS[m][1])
            scope = meta["markets"][m]
            checked(package/f"{m}.parquet", scope["sha256"])
            db.read_parquet(str(package/f"{m}.parquet")).create_view("tape", replace=True)
            db.read_csv(str(root/"directory.csv"), header=True, all_varchar=True).create_view("directory", replace=True)
            db.execute("""create or replace temp table sessions as
                       select ordinality-1 i, d::date as day from unnest(?) with ordinality t(d,ordinality)""",
                       [scope["days"]])
            us = m == "US"
            db.read_parquet(str(root/("ratings.parquet" if us else "signals.parquet"))).create_view("source", replace=True)
            criteria = ("grade='Silver' and identity_ok and clean and liquid and traded and not peer and q.k=s.i"
                        if us else "tier='Cash5' and gap_bp between 0 and 5 and q.code=d.code and q.currency=d.currency")
            db.execute(f"""create or replace temp table targets as
                select q.id, s.i k, s.day as fill,d.code,d.isin,d.asset_class,d.currency
                from source q join directory d on d.id::bigint=q.id
                join sessions s on s.day=q.fill::date
                where {criteria} and year(s.day) between 2011 and 2020 and s.i>=252
                and q.asset_class=d.asset_class and d.identity_status='directory_only' and length(d.isin)=12
                and not exists(select 1 from holds h where market=? and h.code=d.code and h.fill=s.day)
                and not exists(select 1 from gold g where g.market=? and g.id=q.id and g.k=s.i)
                qualify count(*) over(partition by q.id,s.i)=1""", [m,m])
            db.execute("""create or replace temp table extra as
                select c.id,c.i,c.ret,c.amount,c.ex_date::date ex_date
                from cash c join sessions s on s.i=c.i and s.day=c.ex_date::date
                join tape p on p.id=c.id and p.i=c.i-1 and p.px=c.prior_px
                anti join tape t on t.id=c.id and t.i=c.i
                where c.market=? and c.amount>0 and c.amount<=.05*c.prior_px
                and c.px>0 and isfinite(c.px) and c.ret> -1 and isfinite(c.ret)
                and abs(c.px/(c.prior_px-c.amount)-1-c.vendor_return)<=.0001
                and abs((c.px+c.amount)/c.prior_px-1-c.ret)<1e-10
                and abs(c.ret-c.vendor_return)<=.0005
                qualify count(*) over(partition by c.id,c.i)=1""",[m])
            # A trade on k is measured after ranking, never required to form a signal.
            db.execute("""create or replace temp table expanded as
                with series as (
                 select id,i,ret,null::date ex_date from tape semi join extra using(id)
                 union all select id,i,ret,ex_date from extra
                ), factors as (
                 select id,i+1 k,count(*) over w n,count(ex_date) over w events,
                  max(ex_date) over w as ex_date,
                  exp(sum(ln(1+ret)) over short_window)-1 momentum_63,
                  stddev_samp(ret) over short_window*sqrt(252) volatility_63
                 from series window w as (partition by id order by i range between 251 preceding and current row),
                  short_window as (partition by id order by i range between 62 preceding and current row)
                )
                select q.*,f.ex_date,f.momentum_63,f.volatility_63,t.id is not null strict_fill
                from factors f join targets q using(id,k)
                left join tape t on q.id=t.id and q.k=t.i
                where f.n=252 and f.events=1 and f.ex_date<q.fill order by q.k,q.id""")
            print(m,db.sql("select count(*),count(distinct id),countif(strict_fill) from expanded").fetchone(),flush=True)
            db.sql("""select id,code,isin,currency,ex_date,count(*) windows,countif(strict_fill) tradable
                      from expanded group by all order by tradable desc,id,ex_date""").write_csv(
                          str(out/f"{m}-review.csv"), header=True)
            db.table("expanded").write_csv(str(out/f"{m}-candidates.csv"),header=True)


if __name__ == "__main__":
    build(*map(Path, sys.argv[1:]))
