"""Rebuild a private PSE discovery panel and rerun 2020 comparisons after verified closures."""
from collections import defaultdict
import csv
import json
from math import isfinite, prod, isclose
from statistics import stdev
from pathlib import Path
import sys

import duckdb

from quantlab.gold_lab import checked, leg, schedule
from quantlab.gold_documents import DOCUMENTS
from quantlab.gold_reviewed import PARENT

# Philippine Stock Exchange notices and 2Q 2020 report, page 98.
CLOSURES = {
    "PSE.pdf": (DOCUMENTS["PSE"][1], ["2020-01-13"]),
    "PSE-March.pdf": ("2c3bc63cbb2e548c3830a5a0590f983fe8241c8f810050facf66ef626da557af",
                      ["2020-03-17","2020-03-18"]),
    "PSE-November.pdf": ("d3ada034ace134517e0de489221a526b6d8ab8534bcd3016febcde5037a8bf09",
                         ["2020-11-12"]),
}


PANEL_FILES = {
    "bars-new-0.parquet":"adeabd52469b71856e8c1f8fe8f6cb8f02ce167ebee8054c5842401b8cde02e9",
    "bars-new-120.parquet":"61c2df1e86c8ab73ce4310aebbbdce31152a9dbc7b4a10d58855d9f52f077028",
    "directory.csv":"485d0688711a6e51cc0b1cc46c743081db2a88ea4c4848a243ccfc0a5065dd4d",
    "all_actions.parquet":"21a1c00308dc5044cb28f9f218a38781baa2b78a707be6c60ed020c2a3ca2136",
    "../CASH_WINDOW_REVIEW.csv":"9180d357b83bc18592fda7c968dc45654e107e18b8ab61f5793e203b0213993e",
}


def conflict_dates(days, remove, raw):
    # A contradiction discovered later cannot erase an earlier investable period.
    indices = {days.index(day) for day in remove}
    return {key:min(indices.intersection(bars)) for key,bars in raw.items()
            if not indices.isdisjoint(bars)}


def bridge(previous, current):
    """Require two traded closes, no action (checked separately), and consistent adjustments."""
    if not previous or not current:
        return None
    for px,adj,volume,status,recovered,unmatched,ret in (previous,current):
        if recovered or unmatched or not all(x and isfinite(x) and x>0 for x in (px,adj,volume)):
            return None
    if (previous[3]!=9 or current[3]!=3 or previous[6] is None
            or not isfinite(previous[6]) or previous[6]<=-1):
        return None
    gross=current[0]/previous[0]
    if .5<gross<2 and abs(gross-current[1]/previous[1])<=.0001:
        return gross-1
    return None


def rebuild(db, history, days, remove):
    panel=history/"breadth-v28/PSE"
    db.read_parquet([str(panel/f) for f in PANEL_FILES if f.startswith("bars-")],union_by_name=True).create_view("bars",replace=True)
    db.read_parquet(str(panel/"all_actions.parquet")).create_view("actions",replace=True)
    names={}
    with (panel/"directory.csv").open() as f:
        for r in csv.DictReader(f):
            if r["identity_status"]=="directory_only" and r["currency"]=="PHP" and r["isin"]:
                names[int(r["id"])]=r
    with (history/"breadth-v28/CASH_WINDOW_REVIEW.csv").open() as f:
        holds={(r["code"],r["fill"]) for r in csv.DictReader(f) if r["market"]=="PSE"}
    actions=defaultdict(set)
    for key,day in db.sql("select id,cast(ex_date as date) from actions").fetchall():
        actions[key].add(str(day))
    old=[i for i,d in enumerate(days) if d not in remove]
    calendar=[days[i] for i in old]
    if len(old)+len(remove)!=len(days) or calendar[-1]>"2020-12-31":
        raise ValueError("Unexpected discovery calendar")
    raw=defaultdict(dict)
    for key,i,*bar in db.sql("select id,i,px,adj,volume,status,recovered,unmatched,ret from bars").fetchall():
        if i in raw[key]:
            raise ValueError("Duplicate listing bar")
        raw[key][i]=bar
    conflicts=conflict_dates(days,remove,raw)
    tape=defaultdict(dict)
    fixes=[]
    for key,bars in raw.items():
        for j,i in enumerate(old):
            if key in conflicts and i>=conflicts[key]:
                break
            if i not in bars:
                continue
            px,adj,vol,status,recovered,unmatched,ret=bars[i]
            if j and i!=old[j-1]+1:
                if any(calendar[j-1]<d<=calendar[j] for d in actions[key]):
                    continue
                ret=bridge(bars.get(old[j-1]),bars[i])
                if ret is None:
                    continue
                fixes.append((key,calendar[j-1],calendar[j],ret))
            elif status!=9 or recovered or unmatched:
                continue
            if ret is not None and isfinite(ret) and ret> -1 and all(
                    x and x>0 and isfinite(x) for x in (px,vol,adj)):
                tape[key][j]=(ret,px)
    recent={}
    eligible=defaultdict(list)
    for j,day in enumerate(calendar):
        if j<252 or day[:7]==calendar[j-1][:7] or day<"2018-01-01":
            continue
        paths=defaultdict(list)
        for key,bars in raw.items():
            path=tuple(bars[i][0] if i in bars else None for i in old[j-63:j])
            if None not in path and min(path)>0 and len(set(path))>=10:
                paths[path].append(key)
        for ids in paths.values():
            if len(ids)>1:
                recent.update(dict.fromkeys(ids,j))
        if day<"2020-01-01":
            continue
        for key,r in names.items():
            if j-recent.get(key,-999)<252 or (r["code"],day) in holds:
                continue
            if not all(x in tape[key] for x in range(j-252,j)):
                continue
            returns=[tape[key][x][0] for x in range(j-63,j)]
            eligible[j].append((key,r["code"],r["asset_class"],prod(1+x for x in returns)-1,stdev(returns)*252**.5))
    return calendar,tape,eligible,conflicts,fixes


def run(panel, packets=None):
    calendar,tape,eligible,_,_=panel
    scope=dict(days=calendar,last={})
    results={}
    for asset in ("Common Stock","ETF"):
        for frequency in ("monthly","quarterly"):
            plan=dict(start=2020,end=2020,count=3,frequency=frequency,estimate=False)
            fills,end=schedule(calendar,plan)
            for rule,col,sign in [("momentum_63",3,-1),("reversal_63",3,1),("volatility_63",4,1)]:
                selected={}
                for j in fills:
                    rows=[r for r in eligible[j] if r[2]==asset]
                    selected[j]=sorted((r[0],r[1],len(rows)) for r in
                                       sorted(rows,key=lambda r:(sign*r[col],r[0]))[:3])
                result=leg(selected,rule,plan,scope,fills,end,tape,{})
                if packets is not None and "blocker" not in result:
                    packets.append(dict(asset=asset,frequency=frequency,rule=rule,
                                        days=calendar[fills[0]:end+1],legs=[result]))
                b=result.get("blocker",{})
                results[asset,frequency,rule]=(b.get("kind","complete"),b.get("code",""),b.get("day",""))
    return results


def audit(history,package,proof,baseline,out):
    checked(baseline,"a8f8d7c6e4a059211c69588b746322ee13acc04377bde2156b694bd286329a5b")
    for filename,digest in PANEL_FILES.items():
        checked(history/"breadth-v28/PSE"/filename,digest)
    checked(package/"execution.json",PARENT)
    meta=json.loads((package/"execution.json").read_text())
    checked(package/"gold.parquet",meta["signals"])
    days=meta["markets"]["PSE"]["days"]
    remove=set()
    for filename,(digest,dates) in CLOSURES.items():
        checked(proof/filename,digest)
        remove.update(dates)
    with duckdb.connect(config={"threads":2}) as db:
        original=rebuild(db,history,days,set())
        db.read_parquet(str(package/"gold.parquet")).create_view("frozen")
        expected_signals={(str(day),key):(mom,vol) for day,key,mom,vol in db.sql(
            "select fill,id,momentum_63,volatility_63 from frozen where market='PSE' and year(fill)=2020"
        ).fetchall()}
        calculated={(days[j],key):(mom,vol) for j,rows in original[2].items()
                    for key,_,_,mom,vol in rows}
        if calculated.keys()!=expected_signals.keys() or any(
            not isclose(x,y,rel_tol=1e-10,abs_tol=1e-12) for k in calculated
            for x,y in zip(calculated[k],expected_signals[k],strict=True)):
            raise ValueError("Original signals did not reproduce")
        revised=rebuild(db,history,days,remove)
    prior=run(original)
    with baseline.open() as f:
        expected={(r["asset"],r["frequency"],r["rule"]):(r["status"],r["code"],r["day"])
                  for r in csv.DictReader(f) if r["market"]=="PSE" and r["year"]=="2020"
                  and r["snapshot"]==PARENT}
    if prior!=expected:
        raise ValueError("Baseline replay mismatch")
    packets=[]
    new=run(revised,packets)
    out.mkdir(exist_ok=True,mode=0o700)
    def write(name,header,rows):
        with (out/name).open("w") as f:
            w=csv.writer(f)
            w.writerow(header.split())
            w.writerows(rows)
    write("requalification.csv","asset frequency rule before code day after next_code next_day",
          [(*k,*prior[k],*new[k]) for k in prior])
    write("signals.csv","fill id code asset momentum_63 volatility_63",
          [(revised[0][j],*r) for j,rows in revised[2].items() for r in sorted(rows)])
    write("bridges.csv","id previous session economic_return",sorted(revised[4]))
    (out/"experimental_packets.json").write_text(json.dumps(packets,allow_nan=False))
    (out/"calendar.json").write_text(json.dumps(dict(days=revised[0],blocked_from={k:days[i] for k,i in revised[3].items()},
                                                    closures=sorted(remove),parent=PARENT)))


if __name__=="__main__":
    audit(*map(Path,sys.argv[1:]))
