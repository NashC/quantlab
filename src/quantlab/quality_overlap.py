"""Bound cross-source differences to selected signals and realized holding intervals."""
from collections import defaultdict
from decimal import Decimal
import json

from quantlab import rotation_dates
from quantlab.historian import require


def severity(field,item):
    a,b = item["archive"],item["reference"]
    if a is None or b is None:
        return "missing side"
    if field=="dividends" and abs(Decimal(a)-Decimal(b))<=Decimal("0.0005"):
        return "small dividend gap"
    return {"price":"close gap","dividends":"dividend gap","splits":"split gap"}[field]


def overlaps(field,day,first,signal,fill,stop,filled,passive):
    # 252 returns require 253 closing levels. Cash/splits on the first level
    # or fill are already reflected in the acquired units and aren't earned.
    level = field=="price"
    prior = not passive and (first<=day if level else first<day) and day<=signal
    held = bool(filled and (fill<=day if level else fill<day) and day<=stop)
    return prior,held,held and level and day in (fill,stop)


def build(db,replay):
    calendar = rotation_dates.sessions(dict(start_year=2011,end_year=2025))
    first = {calendar[i]:(calendar[i-253],calendar[i-1]) for i in range(253,len(calendar))
             if calendar[i][:7]!=calendar[i-1][:7]}
    diffs = defaultdict(list)
    for code,field,session,evidence in db.execute("SELECT * FROM comparisons"):
        item = json.loads(evidence)
        diffs[code].append((field,session,severity(field,item)))
    db.executescript("""
        CREATE TABLE overlap(name TEXT,planned TEXT,code TEXT,field TEXT,session TEXT,
            category TEXT,in_signal INTEGER,in_holding INTEGER,at_mark INTEGER,
            PRIMARY KEY(name,planned,code,field,session)) WITHOUT ROWID;
        CREATE TABLE run_review(name TEXT,start_year INTEGER,identity_targets INTEGER,
            unfilled INTEGER,signal_prices INTEGER,holding_prices INTEGER,mark_prices INTEGER,
            holding_actions INTEGER,small_dividends INTEGER, PRIMARY KEY(name,start_year));
    """)
    sales = {(s,c):d for s,r in replay["results"]["2011"].items()
             for d,c,why in r["exceptions"] if why=="announced_sale"}
    targets = db.execute("""SELECT t.scenario,t.planned,t.signal,t.fill,t.code,t.filled,h.through,h.status
        FROM runs.targets t LEFT JOIN life.holdings h
        ON t.scenario=h.scenario AND t.code=h.code AND t.fill=h.fill""")
    for name,planned,signal,fill,code,filled,stop,status in targets:
        require(planned in first and first[planned][1]==signal and signal<planned<=fill
                and stop and fill<=stop and (status=="unfilled")== (filled==0),"Mismatched holding")
        if status=="sale_before_exit":
            sale = sales.get((name,code))
            require(sale and fill<=sale<stop,"Missing scheduled exit")
            stop = sale
        for field,d,category in diffs.get(code,()):
            flags = overlaps(field,d,first[planned][0],signal,fill,stop,filled,name in {"SPY","QQQ"})
            if any(flags):
                db.execute("INSERT INTO overlap VALUES(?,?,?,?,?,?,?,?,?)",
                           (name,planned,code,field,d,category,*flags))
    # Count a given discrepancy only once per path and restart, even if many
    # consecutive lookbacks overlap it or a close marks two holding periods.
    for year in replay["results"]:
        db.execute("""INSERT INTO run_review
          WITH hits AS (
            SELECT name,code,field,session,category,max(in_signal) sig,max(in_holding) held,max(at_mark) mark
            FROM overlap WHERE planned>=? GROUP BY name,code,field,session,category
          ), flags AS (
            SELECT name,sum(field='price' AND sig) sp,sum(field='price' AND held) hp,
                   sum(mark) mp,sum(field!='price' AND held) ha,
                   sum(category='small dividend gap' AND held) small
            FROM hits GROUP BY name
          ), ids AS (
            SELECT scenario name,sum(i.identity='quarantine') idq,sum(t.filled=0) missed
            FROM runs.targets t JOIN instruments i USING(code) WHERE t.planned>=? GROUP BY scenario
          )
          SELECT name,?,idq,missed,coalesce(sp,0),coalesce(hp,0),coalesce(mp,0),
                 coalesce(ha,0),coalesce(small,0) FROM ids LEFT JOIN flags USING(name)
          """,(year+"-01-01",year+"-01-01",int(year)))
    result = {}
    for year in replay["results"]:
        row = db.execute("""SELECT count(*),sum(identity_targets>0),sum(signal_prices>0),
            sum(holding_prices>0),sum(mark_prices>0),sum(holding_actions>0),sum(unfilled>0)
            FROM run_review WHERE start_year=?""",(int(year),)).fetchone()
        result[year] = dict(zip(("runs","identity","signal","holding","marks","actions","unfilled"),row))
    return result
