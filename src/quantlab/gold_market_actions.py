"""Reconcile dated actions against adjacent raw and adjusted closes, without editing tapes."""
from collections import Counter
from math import isfinite
from pathlib import Path
import json
import sys

import duckdb

from quantlab.gold_endpoint_accounts import check_inputs, bind_actions
from quantlab.gold_flag_investigation import split_check
from quantlab.gold_lab import checked
from quantlab.gold_reviewed import PARENT
from quantlab.gold_us_actions import inventory
from quantlab.historian import require


def classify(kind, amount, wrong, count, index, prev, adjprev, close, adj):
    if index is None:
        return "off session"
    if count != 1:
        return "multiple events"
    if not amount or not isfinite(amount) or amount <= 0 or kind not in ("cash","split"):
        return "invalid terms"
    if kind == "cash" and wrong is not False:
        return "unit review"
    if not all(x and isfinite(x) and x > 0 for x in (prev,adjprev,close,adj)):
        return "missing or ambiguous prices"
    if kind == "split":
        return split_check((prev,adjprev),(close,adj),amount)
    if amount >= prev:
        return "invalid terms"
    factor = adj/adjprev
    add = abs(factor*prev/(close+amount)-1) <= .0001
    reinvest = abs(factor*(prev-amount)/close-1) <= .0001
    return ("both conventions" if add and reinvest else "cash added" if add
            else "reinvestment" if reinvest else "basis review")


def build(root, history, out):
    checked(root/"execution.json",PARENT)
    meta=json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    summary={}
    with duckdb.connect(config={"threads":2}) as db, out.open("x") as stream:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        folders=check_inputs(db,history)
        inventory(db,history,meta["markets"]["US"]["days"])
        for market,scope in sorted(meta["markets"].items()):
            folder=folders.get(market,history/"breadth-v14")
            # Count the physical source separately so a stale view cannot silently drop a market.
            source=history/"canonical-v3/actions.parquet" if market=="US" else folder/"all_actions.parquet"
            expected=db.execute("""select count(*) from read_parquet(?)
                where id in (select id from gold where market=?)
                and ex_date between '2011-01-01' and '2020-12-31'""",[str(source),market]).fetchone()[0]
            bind_actions(db,market,folder)
            db.read_parquet(str(folder/"bars-*.parquet"),union_by_name=True).create_view("prices",replace=True)
            rows=db.execute("""
                with dates as (select d::date ex_date,ordinality-1 i from unnest(?) with ordinality u(d)),
                actions as (
                 select *,sum(events) over(partition by id,ex_date) n from a
                 semi join (select id from gold where market=?) using(id)
                 where ex_date between '2011-01-01' and '2020-12-31'),
                bars as (select id,i,px,adj from prices qualify count(*) over(partition by id,i)=1)
                select a.id,a.ex_date,a.receipt,a.kind,a.amount,a.wrong_unit,a.n,d.i,
                       p.px,p.adj,q.px,q.adj
                from actions a left join dates d using(ex_date)
                left join bars p on a.id=p.id and p.i=d.i-1
                left join bars q on a.id=q.id and q.i=d.i
                order by a.id,a.ex_date,a.receipt,a.ordinal""",[scope["days"],market]).fetchall()
            require(len(rows)==expected, f'Action count changed for {market}')
            counts=Counter()
            for key,day,receipt,*args in rows:
                reason=classify(*args)
                counts[args[0]+" / "+reason]+=1
                stream.write(json.dumps([market,key,str(day),receipt,*args,reason],allow_nan=False)+"\n")
            summary[market]=dict(counts)
        check_inputs(db,history)
    with out.with_suffix(".summary.json").open("x") as stream:
        json.dump(dict(release=PARENT,markets=summary,promotions=0),stream,indent=2)


if __name__=="__main__":
    build(*map(Path,sys.argv[1:]))
