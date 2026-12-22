"""Reconcile the 2021 gap and run matched liquidity and listing sensitivities."""
from collections import Counter, defaultdict
from datetime import date
import argparse
import json
import math
from pathlib import Path

import numpy as np

from quantlab import archive_catalog, archive_engine, archive_matrix, archive_qualification
from quantlab import listing_evidence as listing, rolling_universe as roll
from quantlab.archive_exits import blocked, linkage, register
from quantlab.codec import digest, json_bytes
from quantlab.explore_studio import DEFAULT_ROOT
from quantlab.historian import require

RECEIPTS = {
    2011:"3ff11c0583a90a14bd397a49490f11950a212cfc91770d17456186ea93f24c83",
    2016:"84b00afcb9605ace45fd47eea6b71d0b3f51f7df934a867f1b4986996c375d57",
    2021:"7a71449ebd6d40f89a0f8a7bf705e7f99676089797d308dca506a3f27e1cd136",
}


def rank_panel(days,codes,data,mask,events):
    ranked = {}
    for i in range(days.index("2011-01-03"),len(days)):
        if days[i][:7]==days[i-1][:7]:
            continue
        ids = roll.eligible(data,i,252)
        ids = np.array([j for j in ids if mask[j] and (codes[j] not in events or
                        not blocked(events[codes[j]],days[i-1],days[i]))])
        score = np.log1p(data["ret"][i-253:i-1][:,ids]).sum(axis=0)
        ranked[i] = ids[np.argsort(-score.round(12),kind="stable")]
    return ranked


def select(days,codes,data,ranked,events,year,minimum,policy):
    result = {}
    for i,ids in ranked.items():
        if int(days[i][:4]) < year:
            continue
        if minimum:
            ids = ids[data["dollars"][i-64:i-1][:,ids].mean(axis=0)>=minimum]
        prior = days[i-1]
        if policy!="original":
            ids = np.array([j for j in ids if
                            (codes[j] not in events or not blocked(events[codes[j]],prior,days[i],True))
                            and (policy=="avoid" or listing.permitted(codes[j],prior,days[i-253],policy=="reset"))])
        require(len(ids)>=20,"Incomplete selection")
        result[i] = ids,ids[:20]
    return result


def fixed(root,days,codes,data,year,spec,checkpoint):
    saved = archive_matrix._get(root/"archive-runs",RECEIPTS[year])
    plan = saved["plan"]
    packet,base,volume = archive_matrix._load(root/"archive-matrices",plan["matrix"],plan["symbols"],with_volume=True)
    offset = days.index(packet["days"][0])
    cols = np.array([codes.index(s) for s in plan["symbols"]])
    require(days[offset:]==packet["days"] and packet["source"]==dict(checkpoint=checkpoint,pin=None)
            and np.allclose(base,data["ret"][offset:,cols],rtol=0,atol=1e-12)
            and packet["creator"]==saved["creator"] and not saved["creator"]["dirty"],"Source mismatch")
    settings = plan["settings"]
    require(all(settings[k]==v for k,v in spec.items()) and settings.get("ranking","momentum")=="momentum",
            "Unexpected fixed specification")
    result = archive_engine.run(packet["days"],plan["symbols"],base,settings,dollar_volume=volume)
    require(digest(json_bytes(dict(saved,result=result)))==RECEIPTS[year],"Replay mismatch")
    if settings.get("min_dollar_volume"):
        require(np.allclose(volume,data["dollars"][offset:,cols],rtol=1e-12,atol=1e-8),"Volume mismatch")
    return cols,result["accounts"]["strategy"],settings.get("min_dollar_volume",0)


def fixed_series(days,data,cols,year,minimum):
    result = {}
    for i in range(253,len(days)):
        if int(days[i][:4])<year or days[i][:7]==days[i-1][:7]:
            continue
        ids = cols
        if minimum:
            ids = cols[data["dollars"][i-64:i-1][:,cols].mean(axis=0)>=minimum]
        scores = np.log1p(data["ret"][i-253:i-1][:,ids]).sum(axis=0)
        result[i] = ids,ids[np.argsort(-scores.round(12),kind="stable")[:20]]
    return result


def run(days,rows,data,root,checkpoint):
    codes = [r["code"] for r in rows]
    require(codes==sorted(set(codes)),"Unsorted or duplicate directory")
    directory = dict(zip(codes,rows))
    events = {e.code:e for e in register() if linkage(e,directory)=="matched"}
    counts = Counter(r["isin"] for r in rows if r["identities"]==1)
    mask = np.array([archive_qualification._blocked(dict(r,observed=len(days)),counts,days) is None
                     for r in rows])
    ranked = rank_panel(days,codes,data,mask,events)
    results,books,orders = {},{},{}
    for year in (2021,2016,2011):
        spec = dict(start_year=year,end_year=2025,frequency="monthly",fee_bp=5,top_n=20,lookback=252)
        cols,reference,threshold = fixed(root,days,codes,data,year,spec,checkpoint)
        for minimum in (0,1000000):
            for policy in (["fixed","original","avoid","venue","reset"] if year==2021 else ["fixed","venue","reset"]):
                label = f"{year}_{minimum}_{policy}"
                series = (fixed_series(days,data,cols,year,minimum) if policy=="fixed" else
                          select(days,codes,data,ranked,events,year,minimum,policy))
                require(len(series)==(2026-year)*12,"Missing month")
                book = []
                metrics,log = roll.replay(days,codes,data,series,spec,{} if policy=="fixed" else events,
                                          ledger=book,max_gap=2)
                if policy=="fixed" and minimum==threshold:
                    for key in ("ending_wealth","cagr","cost","turnover"):
                        require(abs(metrics[key]-reference[key])<1e-7,"Fixed replay mismatch")
                metrics.update(months=len(series),first=len(next(iter(series.values()))[0]),
                               last=len(series[max(series)][0]))
                results[label] = metrics
                if year==2021 and minimum==0:
                    books[policy] = book
                orders[label] = {days[i]:[codes[j] for j in pick] for i,(_,pick) in series.items()}
    return results,books,orders


def normalise(book,ending):
    """Turn pre-trade dollar P&L into additive monthly return components."""
    pnl = defaultdict(Counter)
    for day,symbol,value in book:
        pnl[day][symbol] += value
    nav = archive_engine._INITIAL
    returns = {}
    for day in sorted(pnl):
        returns[day] = {k:v/nav for k,v in pnl[day].items()}
        nav += math.fsum(pnl[day].values())
        require(nav>0,"Nonpositive wealth")
    require(abs(nav-ending)<1e-7,"Ledger did not reconcile")
    return returns


def log_slope(a,b):
    """Divided difference of log at two positive gross returns."""
    require(min(a,b)>0,"Nonpositive growth")
    return 1/b if a==b else math.log1p((a-b)/b)/(a-b)


def attribute(left,right,years):
    require(left.keys()==right.keys() and years>0,"Incompatible periods")
    rows = []
    totals = [0.,0.]
    for day in sorted(left):
        a,b = left[day],right[day]
        x,y = 1+math.fsum(a.values()),1+math.fsum(b.values())
        totals[0] += math.log(x)
        totals[1] += math.log(y)
        slope = log_slope(x,y)
        for s in sorted(a.keys()|b.keys()):
            l,r = a.get(s,0.),b.get(s,0.)
            rows.append((day,s,l,r,(l-r)*slope))
    x,y = (math.exp(z/years) for z in totals)
    scale = 100/years/log_slope(x,y)
    return [(d,s,l,r,v*scale) for d,s,l,r,v in rows]


def breakdown(results,books,days,rows,data,classified):
    meta = {r["code"]:r for r in classified}
    require(len(meta)==len(rows) and all(meta[r["code"]]["receipt_hash"]==r["receipt_hash"]
            for r in rows),"Catalog directory mismatch")
    left,right = (results["2021_0_"+k] for k in ("fixed","original"))
    years = (date.fromisoformat(days[-1])-date.fromisoformat(books["fixed"][0][0])).days/365.25
    detail = attribute(normalise(books["fixed"],left["ending_wealth"]),
                       normalise(books["original"],right["ending_wealth"]),years)
    target = 100*(left["cagr"]-right["cagr"])
    groups = defaultdict(Counter)
    first = {}
    for j,r in enumerate(rows):
        idx = np.flatnonzero(np.isfinite(data["close"][:,j]))
        if len(idx):
            first[r["code"]] = days[idx[0]]
    for day,s,_,_,value in detail:
        groups["instrument"][s] += value
        groups["entry_year"][day[:4]] += value
        for field in ("asset","leverage","direction","review"):
            groups[field][meta[s][field] or "unknown" if s!="fees" else s] += value
        cohort = "fees" if s=="fees" else ("through_2020" if first[s] < "2021" else first[s][:4])
        groups["first_usable_year"][cohort] += value
    for group in groups.values():
        require(abs(math.fsum(group.values())-target)<1e-8,"Attribution mismatch")
    return dict(fixed_minus_rolling_pp=target,contributions_pp=groups),detail,first


def publish(db,days,rows,data,root,folder,audit):
    key = audit["report_sha256"]
    require(key==digest(json_bytes({k:v for k,v in audit.items() if k!="report_sha256"})),
            "Audit checksum mismatch")
    meta,classified = archive_catalog._read(folder,audit["catalog"])
    require(meta["checkpoint"]==audit["checkpoint"],"Different catalog checkpoint")
    results,books,orders = run(days,rows,data,root,audit["checkpoint"])
    summary,detail,first = breakdown(results,books,days,rows,data,classified)
    directory = {r["code"]:r for r in rows}
    records = audit["windows"]["2021"]["records"]
    followup = listing.followup(records,directory)
    original = {e.code:e for e in register() if linkage(e,directory)=="matched"}
    db.execute("""CREATE TABLE attribution(fill TEXT,code TEXT,fixed_component REAL,
        rolling_component REAL,contribution_pp REAL, PRIMARY KEY(fill,code))""")
    db.executemany("INSERT INTO attribution VALUES(?,?,?,?,?)",detail)
    db.execute("""CREATE TABLE selections(scenario TEXT,fill TEXT,rank INTEGER,code TEXT,
        PRIMARY KEY(scenario,fill,rank)) WITHOUT ROWID""")
    db.executemany("INSERT INTO selections VALUES(?,?,?,?)",(
        (key,fill,idx,s) for key,series in orders.items() for fill,picks in series.items()
        for idx,s in enumerate(picks,1)))
    db.execute("""CREATE TABLE classifications(code TEXT PRIMARY KEY,first_usable TEXT,asset TEXT,
        leverage TEXT,direction TEXT,review TEXT)""")
    db.executemany("INSERT INTO classifications VALUES(?,?,?,?,?,?)",(
        (r["code"],first.get(r["code"]),r["asset"],r["leverage"],r["direction"],r["review"])
        for r in classified))
    db.execute("""CREATE TABLE outcomes(code TEXT PRIMARY KEY,last_usable TEXT, status TEXT,
        final_rate TEXT, source TEXT, evidence TEXT)""")
    statuses = Counter()
    for r in records:
        if r["stage"]!="ends_early":
            continue
        code = r["code"]
        evidence = followup.get(code,{})
        status = evidence.get("status","unresolved")
        if code in original:
            require(not evidence,"Overlapping event evidence")
            evidence = original[code]._asdict()
            status = "previously_linked"
        statuses[status] += 1
        db.execute("INSERT INTO outcomes VALUES(?,?,?,?,?,?)",
                   (code,r["last_usable"],status,evidence.get("final_rate") or evidence.get("usd") or None,
                    evidence.get("source"),json.dumps(evidence,sort_keys=True)))
    require(sum(statuses.values())==187,"Incomplete cohort")
    months = Counter()
    for day,_,_,_,v in detail:
        months[day] += v
    periods = {}
    for scenario,book in books.items():
        components = normalise(book,results["2021_0_"+scenario]["ending_wealth"])
        periods[scenario] = {str(y):math.prod(1+math.fsum(a.values()) for d,a in components.items()
                                             if d.startswith(str(y)))-1 for y in range(2021,2026)}
    summary.update(results=results,monthly_gap_pp=months,entry_year_returns=periods,
                   status_counts=statuses,listing_starts=listing.START,notices=listing.NOTICE,
                   receipts={str(y):v for y,v in RECEIPTS.items()},audit=key,catalog=audit["catalog"],
                   checkpoint=audit["checkpoint"],retrospective=True,research_authorized=False,
                   historical_eligibility_verified=False)
    db.execute("CREATE TABLE metadata(report TEXT)")
    db.execute("INSERT INTO metadata VALUES(?)",(json_bytes(summary).decode(),))
    return summary


def main():
    import os
    import sqlite3
    from tempfile import TemporaryDirectory
    from quantlab.explore_variants import _folder
    from quantlab import world_trade_dates as dates
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("audit",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    parent = _folder(args.output.parent)
    require(not args.output.exists(),"Use a new output")
    audit = json.loads(args.audit.read_bytes())
    packet,_ = archive_matrix._load(DEFAULT_ROOT/"archive-matrices",audit["windows"]["2011"]["matrix"])
    days = packet["days"]
    with archive_catalog.verified_snapshot(dates.DEFAULT_DATABASE,dates.DEFAULT_QUALITY) as (source,(check,rows)):
        require(packet["source"]==dict(checkpoint=check,pin=None) and audit["checkpoint"]==check,
                "Different source")
        data = roll.extract(source,days,[r["code"] for r in rows],liquidity=True)
    with TemporaryDirectory(dir=parent) as tmp:
        path = Path(tmp)/"report.sqlite"
        path.touch(mode=0o600)
        db = sqlite3.connect(path)
        try:
            with db:
                report = publish(db,days,rows,data,DEFAULT_ROOT,args.folder,audit)
            require(db.execute("PRAGMA integrity_check").fetchall()==[("ok",)],"SQLite integrity failure")
        finally:
            db.close()
        report["sqlite_sha256"] = digest(path.read_bytes())
        os.link(path,args.output)
    print(json_bytes(report).decode(),end="")


if __name__=="__main__":
    main()
