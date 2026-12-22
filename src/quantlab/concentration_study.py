"""Retrospective primary-exposure and liquidity sensitivity on the frozen US universe."""
from collections import Counter
import argparse
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

import numpy as np

from quantlab import archive_catalog, archive_matrix, archive_qualification
from quantlab import economic_groups as econ, rolling_universe as roll, universe_attribution as study
from quantlab.archive_exits import linkage, register
from quantlab.codec import digest, json_bytes
from quantlab.explore_studio import DEFAULT_ROOT
from quantlab.explore_variants import _folder
from quantlab.historian import require

FLOORS = (0,1_000_000,5_000_000,10_000_000,25_000_000)
RULES = ("base","unique","gross05","gross10","gross15")
BASKET = "SPY IWM EFA EEM VNQ IEF TLT GLD DBC LQD HYG".split()


def allocate(ids,rows,day,rule):
    require(rule in RULES,"Unknown concentration rule")
    remaining = 1.
    budget = Counter()
    targets = {}
    for j in ids:
        row = rows[j]
        code = row["code"]
        family = econ.GROUP.get(code,"ticker/"+code)
        mult,source = econ.multiple(row,day)
        require(np.isfinite(mult) and mult>0,"Invalid exposure")
        if rule=="unique" and family in budget:
            continue
        weight = min(.05,remaining)
        if rule.startswith("gross"):
            limit = int(rule[-2:])/100
            weight = min(weight,(limit-budget[family])/mult)
        if weight<=1e-12:
            continue
        targets[j] = weight,family,mult,source
        budget[family] += weight*mult
        remaining -= weight
        if remaining<1e-12:
            break
    require(abs(remaining)<1e-10,"Insufficient eligible gross capacity on "+day)
    return targets


def concentration(targets):
    groups = Counter()
    assumed = single = 0.
    for weight,family,mult,source in targets.values():
        groups[family] += weight*mult
        if source=="assumed":
            assumed += weight
        if family.startswith("ticker/"):
            single += weight
    gross = sum(groups.values())
    return (gross,max(groups.values()),gross**2/sum(x*x for x in groups.values()),
            assumed,single,len(targets),len(groups))


def benchmark(days,codes,data,fills,symbols,k):
    ids = np.array([codes.index(s) for s in symbols])
    result = {}
    for i in fills:
        path = data["ret"][i-253:i-1][:,ids]
        require(np.isfinite(path).all(),"Missing benchmark history")
        order = np.argsort(-np.log1p(path).sum(axis=0).round(12),kind="stable")
        result[i] = {j:(1/k,codes[j],1.,"benchmark") for j in ids[order[:k]]}
    return result


def simulate(days,codes,data,targets,events,year):
    orders = {i:(None,list(t)) for i,t in targets.items() if int(days[i][:4])>=year}
    require(len(orders)==(2026-year)*12,"Missing month")
    actual,delays = execution_dates(days,codes,data,orders,targets)
    metrics,log = roll.replay(days,codes,data,{i:(None,list(t)) for i,t in actual.items()},
                              dict(fee_bp=5),events,max_gap=2,allocations=actual,sales=econ.CLOSURES)
    metrics["delays"] = delays
    stats = np.array([concentration(targets[i]) for i in orders])
    metrics.update(dict(zip(("gross","largest_group","effective_groups","assumed_weight",
                             "singleton_weight","positions","groups"),stats.mean(axis=0).tolist())))
    metrics["peak_group"] = float(stats[:,1].max())
    return metrics,log


def experiments(days,rows,data,byvol):
    codes = [r["code"] for r in rows]
    for minimum in FLOORS:
        for rule in RULES:
            yield str(minimum)+"_"+rule, {i:allocate((j for j in ids if econ.eligible(codes[j],days[i-253],days[i-1],days[i])),rows,days[i],rule)
                                        for i,(ids,_) in byvol[minimum].items()}
    for s in ("SPY","QQQ"):
        yield s,benchmark(days,codes,data,byvol[0],[s],1)
    yield "diversified",benchmark(days,codes,data,byvol[0],BASKET,3)


def execution_dates(days,codes,data,orders,targets):
    actual,delays,held = {},[],set()
    previous = None
    for i in orders:
        j = i
        if previous is not None:
            held = {k for k in held if not (codes[k] in econ.CLOSURES and
                    days[previous]<econ.CLOSURES[codes[k]][1]<days[i])}
        while any(not np.isfinite(data["close"][j,k]) for k in held):
            j += 1
            require(j<len(days) and j<=i+2,"Unpriced existing holding on "+days[i])
        if j!=i:
            delays.append([days[i],days[j]])
        actual[j] = targets[i]
        held = {k for k in targets[i] if np.isfinite(data["close"][j,k])}
        previous = j
    return actual,delays


def passive(days,codes,data,year,symbol):
    start = days.index(roll.archive_engine.rotation_dates.entry(
        {"start_year":year,"end_year":2025}))
    j = codes.index(symbol)
    factor,bridge = roll.growth(data,j,start,len(days)-1)
    require(not bridge,"Passive gap")
    value = 10000*factor/1.0005
    elapsed = (roll.date.fromisoformat(days[-1])-roll.date.fromisoformat(days[start])).days
    return value,(value/10000)**(365.25/elapsed)-1


def publish(db,days,rows,data,folder,prior,checkpoint):
    meta,cat = archive_catalog._read(folder,prior["catalog"])
    require(meta["checkpoint"]==checkpoint==prior["checkpoint"] and
            prior["receipts"]=={str(y):v for y,v in study.RECEIPTS.items()},"Prior mismatch")
    codes = [r["code"] for r in rows]
    require(codes==sorted(set(codes))==[r["code"] for r in cat] and
            all(r["receipt_hash"]==c["receipt_hash"] and r["isin"]==c["isin"]
                for r,c in zip(rows,cat)),"Catalog mismatch")
    directory = dict(zip(codes,rows))
    events = {e.code:e for e in register() if linkage(e,directory)=="matched"}
    counts = Counter(r["isin"] for r in rows if r["identities"]==1)
    mask = np.array([archive_qualification._blocked(dict(r,observed=len(days)),counts,days) is None
                     for r in rows])
    ranked = study.rank_panel(days,codes,data,mask,events)
    byvol = {m:study.select(days,codes,data,ranked,events,2011,m,"reset") for m in FLOORS}
    return record(db,days,cat,data,byvol,events,prior)


def record(db,days,cat,data,byvol,events,prior):
    codes = [r["code"] for r in cat]
    index = {r["code"]:r for r in cat}
    db.execute("""CREATE TABLE exposure(code TEXT PRIMARY KEY,isin TEXT,name TEXT,family TEXT,
        objective REAL,review TEXT,evidence TEXT,change_json TEXT)""")
    db.executemany("INSERT INTO exposure VALUES(?,?,?,?,?,?,?,?)",(
        (r["code"],r["isin"],r["name"],econ.GROUP.get(r["code"]),r["objective"],r["review"],
         r["evidence"],json.dumps(econ.CHANGES.get(r["code"]))) for r in cat))
    db.execute("""CREATE TABLE aliases(old TEXT PRIMARY KEY,successor TEXT,isin TEXT,source TEXT)""")
    for s,(new,url) in econ.ALIASES.items():
        require(index[s]["isin"] and index[s]["isin"]==index[new]["isin"],"Alias conflict")
        db.execute("INSERT INTO aliases VALUES(?,?,?,?)",(s,new,index[s]["isin"],url))
    db.execute("""CREATE TABLE listing_evidence(code TEXT PRIMARY KEY,first_date TEXT,
        notice TEXT,last_trade TEXT,source TEXT)""")
    db.executemany("INSERT INTO listing_evidence VALUES(?,?,NULL,NULL,?)",
                   ((s,first,econ.TREASURY) for s,first in econ.STARTS.items()))
    db.executemany("INSERT INTO listing_evidence VALUES(?,NULL,?,?,?)",
                   ((s,*entry) for s,entry in econ.CLOSURES.items()))
    db.execute("""CREATE TABLE targets(scenario TEXT,signal TEXT,planned TEXT,fill TEXT,code TEXT,
        weight REAL,family TEXT,multiple REAL,basis TEXT,filled INTEGER,
        PRIMARY KEY(scenario,planned,code)) WITHOUT ROWID""")
    db.execute("""CREATE TABLE accounts(scenario TEXT,start_year INTEGER,fill TEXT,wealth REAL,
        rebalance_cost REAL,turnover REAL)""")
    results = {}
    for name,t in experiments(days,cat,data,byvol):
        actual,_ = execution_dates(days,codes,data,t,t)
        db.executemany("INSERT INTO targets VALUES(?,?,?,?,?,?,?,?,?,?)",(
            (name,days[i-1],days[i],days[j],codes[k],w,g,m,src,int(np.isfinite(data["close"][j,k])))
            for i,j in zip(t,actual,strict=True) for k,(w,g,m,src) in t[i].items()))
        for year in (2011,2016,2021):
            metrics,log = simulate(days,codes,data,t,events,year)
            require([r[0] for r in log]==[days[i] for i in actual if int(days[i][:4])>=year],
                    "Inconsistent restart")
            if name in ("SPY","QQQ"):
                value,cagr = passive(days,codes,data,year,name)
                require(abs(value-metrics["ending_wealth"])<1e-6 and abs(cagr-metrics["cagr"])<1e-10,
                        "Passive return mismatch")
            if name in ("0_base","1000000_base"):
                ref = prior["results"][f"{year}_{name.split('_')[0]}_reset"]
                require(abs(metrics["ending_wealth"]-ref["ending_wealth"])<1e-6,"Baseline mismatch")
            if "gross" in name:
                require(metrics["peak_group"]<=int(name[-2:])/100+1e-10,"Cap exceeded")
            results.setdefault(str(year),{})[name] = metrics
            db.executemany("INSERT INTO accounts VALUES(?,?,?,?,?,?)",((name,year,*r) for r in log))
    summary = dict(results=results,checkpoint=prior["checkpoint"],catalog=prior["catalog"],
                   prior_sha256=digest(json_bytes(prior)),retrospective=True,research_authorized=False,
                   historical_eligibility_verified=False,benchmark_basket=BASKET,closures=econ.CLOSURES,
                   treasury=econ.TREASURY,maturity=econ.MATURITY,global_x=study.listing.GLOBAL_X,
                   group_count=len(set(econ.GROUP.values())),mapped=len(econ.GROUP))
    db.execute("CREATE TABLE metadata(report TEXT)")
    db.execute("INSERT INTO metadata VALUES(?)",(json_bytes(summary).decode(),))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("attribution",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    parent = _folder(args.output.parent)
    require(not args.output.exists(),"Use a new output")
    prior = json.loads(args.attribution.read_bytes())
    saved = archive_matrix._get(DEFAULT_ROOT/"archive-runs",study.RECEIPTS[2011])
    packet,_ = archive_matrix._load(DEFAULT_ROOT/"archive-matrices",saved["plan"]["matrix"])
    days = packet["days"]
    with archive_catalog.verified_snapshot(roll.dates.DEFAULT_DATABASE,roll.dates.DEFAULT_QUALITY) as (source,(check,rows)):
        require(packet["source"]==dict(checkpoint=check,pin=None),"Different source")
        data = roll.extract(source,days,[r["code"] for r in rows],liquidity=True)
    with TemporaryDirectory(dir=parent) as tmp:
        path = Path(tmp)/"report.sqlite"
        path.touch(mode=0o600)
        db = sqlite3.connect(path)
        try:
            with db:
                report = publish(db,days,rows,data,args.folder,prior,check)
            require(db.execute("PRAGMA integrity_check").fetchall()==[("ok",)],"SQLite integrity failure")
        finally:
            db.close()
        report["sqlite_sha256"] = digest(path.read_bytes())
        os.link(path,args.output)
    print(json_bytes(report).decode(),end="")


if __name__=="__main__":
    main()
