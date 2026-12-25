"""Retrospective issuer-supported signals. Never change the strict execution tape."""
from collections import Counter, defaultdict
import csv
from decimal import Decimal, ROUND_HALF_UP
import json
from math import prod, sqrt
from pathlib import Path
from statistics import stdev
import sys

import duckdb

from quantlab.gold_lab import checked, schedule, leg
from quantlab.gold_reviewed import PARENT, TAPE
from quantlab.historian import require

SUMMARY = "e2d75077de8ae431ca2994f14c492ae80ccd4769b46fc2210a92bd3774ad4a0b"
EPS = Decimal(".000005")


def diagnostic(row):
    if row["status"] != "amount review":
        return row["status"]
    values = set(map(Decimal, row["evidence_amounts"].split(" | ")))
    if len(values) != 1:
        return "ambiguous"
    value = values.pop()
    archive = Decimal(row["archive_amount"])
    prefix = ""
    # MIAX 2016-11-04 EWU notice. Normalize today's share basis to then-current shares.
    if (tuple(row[k] for k in ("market","code","isin","currency")) ==
            ("US","EWU","US46435G3341","USD") and row["ex_date"] < "2016-11-07"):
        value /= 2
        prefix = "split + "
        if abs(value - archive) <= EPS:
            return "split basis"
    if value.quantize(Decimal(".001"), rounding=ROUND_HALF_UP) == archive:
        return prefix + "possible rounding"
    return prefix + "unresolved"


def rows(path):
    with path.open(newline="") as stream:
        yield from csv.DictReader(stream)


def signals(db, folder, market, days):
    matches = {(int(r["id"]),r["ex_date"]): r for r in rows(folder/f"{market}-events.csv")
               if r["status"] == "matched"}
    marks = {}
    for key,i,px,prior,day in db.execute("""select id,i,px,prior_px,ex_date::date from cash
            where market=? and id in (select unnest(?))""", [market,sorted({k for k,d in matches})]).fetchall():
        r = matches.get((key,str(day)))
        if r is None:
            continue
        amounts = set(map(Decimal, r["evidence_amounts"].split(" | ")))
        require(len(amounts)==1 and days[i]==str(day) and (key,i) not in marks,"Bad issuer date")
        amount = amounts.pop()
        ret = (px + float(amount))/prior - 1
        require(abs(amount-Decimal(r["archive_amount"]))<=EPS and 0<float(amount)<=.05*prior
                and -1<ret<1,"Invalid cash")
        marks[key,i] = ret
    require(len(marks)==len(matches),"Missing dated mark")
    history = defaultdict(dict)
    for key,i,r in db.execute("select id,i,ret from tape where id in (select unnest(?))",
                              [sorted({k for k,i in marks})]).fetchall():
        history[key][i] = r
    extra = defaultdict(list)
    for r in rows(folder/f"{market}-matched.csv"):
        key,k = int(r["id"]),int(r["k"])
        gaps = [i for i in range(k-252,k) if i not in history[key]]
        require(k>=252 and days[k]==r["fill"] and len(gaps)==1 and days[gaps[0]]==r["ex_date"]
                and (key,gaps[0]) in marks, "Unverified history")
        window = [history[key].get(i,marks.get((key,i))) for i in range(k-63,k)]
        extra[r["asset_class"],r["currency"],k].append(
            (key,r["code"],prod(1+x for x in window)-1,stdev(window)*sqrt(252)))
    return extra, marks


def simulate(db, market, scope, extra, marks):
    days = scope["days"]
    for asset,unit,first,last,_ in scope["choices"]:
        group = defaultdict(list)
        for k,key,code,mom,vol in db.execute("""select k,id,code,momentum_63,volatility_63
            from gold where market=? and asset_class=? and currency=? and cash_flag=''""",
            [market,asset,unit]).fetchall():
            group[k].append((key,code,mom,vol))
        for year in range(first,min(2020,last)+1):
            plan = dict(start=year,end=year,count=3,estimate=False,frequency="monthly")
            months,end = schedule(days,plan)
            more = {k:extra.get((asset,unit,k),[]) for k in months}
            if not any(more.values()):
                continue
            for k in months:
                pool = group[k]+more[k]
                require(len(set(x[0] for x in pool))==len(pool),"Overlapping ranks")
            picks = {}
            for rule,index,sign in (("momentum",2,-1),("reversal",2,1),("volatility",3,1)):
                for mode in (0,1):
                    pick = picks[rule,mode] = {}
                    for k in months:
                        pool = group[k] + (more[k] if mode else [])
                        top = sorted(pool,key=lambda x:(sign*x[index],x[0]))[:3]
                        pick[k] = sorted((x[0],x[1],len(pool)) for x in top)
            ids = {x[0] for pick in picks.values() for top in pick.values() for x in top}
            bars = defaultdict(dict)
            for key,i,r,px in db.execute("""select id,i,ret,px from tape where i between ? and ?
                and id in (select unnest(?))""",[months[0],end,sorted(ids)]).fetchall():
                bars[key][i] = (r,px)
            for frequency in ("monthly","quarterly"):
                plan["frequency"] = frequency
                fills,end = schedule(days,plan)
                if not any(more[k] for k in fills):
                    continue
                for rule in ("momentum","reversal","volatility"):
                    changed = [days[k] for k in fills if
                               [x[0] for x in picks[rule,0][k]] != [x[0] for x in picks[rule,1][k]]]
                    pair = [leg(picks[rule,j],rule+"_63",plan,scope,fills,end,bars,{},
                                mark_returns=marks if j else None) for j in (0,1)]
                    yield dict(market=market,asset=asset,currency=unit,year=year,frequency=frequency,
                               rule=rule,changed=changed,days=days[fills[0]:end+1],legs=pair)


def build(package, review, folder, out):
    checked(package/"execution.json",PARENT)
    checked(folder/"summary.json",SUMMARY)
    report = json.loads((folder/"summary.json").read_text())
    require(report["parent"]==PARENT,"Different evidence parent")
    for name,digest in report["outputs"].items():
        checked(folder/name,digest)
    meta = json.loads((package/"execution.json").read_text())
    checked(package/"gold.parquet",meta["signals"])
    checked(review/"sensitivity.parquet",TAPE)
    holds = Counter(diagnostic(r) for r in rows(folder/"conflicts.csv"))
    trials, counts = [], {}
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(package/"gold.parquet")).create_view("gold")
        db.read_parquet(str(review/"sensitivity.parquet")).create_view("cash")
        for market in report["markets"]:
            scope = meta["markets"][market]
            tape = package/f"{market}.parquet"
            checked(tape,scope["sha256"])
            db.read_parquet(str(tape)).create_view("tape",replace=True)
            extra, marks = signals(db,folder,market,scope["days"])
            counts[market] = sum(map(len,extra.values()))
            trials.extend(simulate(db,market,scope,extra,marks))
    totals = Counter(("blocked" if "reason" in a else "complete",
                      "blocked" if "reason" in b else "complete") for a,b in (r["legs"] for r in trials))
    print(counts,holds,totals,len(trials),sum(bool(r["changed"]) for r in trials))
    with out.open("x") as f:
        json.dump(dict(parent=PARENT,summary=SUMMARY,signals=counts,holds=holds,trials=trials),
                  f,sort_keys=True,allow_nan=False,separators=(",",":"))


if __name__=="__main__":
    build(*map(Path,sys.argv[1:]))
