"""Offline evidence expansion on one frozen US release. Never write execution inputs."""
from math import isfinite
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile
from types import SimpleNamespace
import json
import re
import sys

import duckdb

from quantlab.gold_event_readiness import match_cash, lookup
from quantlab.gold_event_review import require
from quantlab.gold_lab import checked, schedule
from quantlab.gold_member_screen import screen
from quantlab.gold_reviewed import PARENT

BASE="91ce2473cb3a600e782fb79e567fc8fb9117024ab7a9f15dbeacae9d652a0ee3"
SOURCES="b7f92d0acb715c0c0dcfc697f1beba56413a798547fcf0ef86847de1f3c8ccb2"


def distributions(original,source):
    pending=[x for x in original["dividends"] if x["check"]=="needs independent source"]
    rows=match_cash(pending,source["dividends"])
    return dict(checked=len(rows),by_result=dict(Counter(x["check"] for x in rows)),
                matched=[x for x in rows if x.get("external_amount")],
                remaining=[list(lookup(x)) for x in rows if not x.get("external_amount")])


def normalize(prior,current,factor):
    a,b,f=map(lambda v:Decimal(str(v)),(prior,current,factor))
    require(all(x.is_finite() and x>0 for x in (a,b,f)))
    # New shares per old share. Translate the old price into post-event units.
    result=dict(prior_in_new_units=float(a/f),price_return=float(b/a-1),
                converted_return=float(b*f/a-1))
    require(all(isfinite(x) for x in result.values()) and result["prior_in_new_units"]>0)
    return result


def units(original,package,days):
    rows=[]
    with duckdb.connect(config={"threads":1}) as db:
        db.read_parquet(str(package/"US.parquet")).create_view("tape")
        for x in original["basis"]:
            i=days.index(x["day"])
            require(db.execute("select px from tape where id=? and i=?",[x["id"],i-1]).fetchall()==[(x["prior"],)])
            candidate=normalize(x["prior"],x["close"],x["split_factor"])
            require(abs(candidate["converted_return"]-x["split_scenario"])<1e-12)
            reason="unverified ratio" if x["check"]!="ratio only" else "price units unresolved"
            if x["code"] in ("EXPE","CHTR","SPF"):
                reason="corporate combination or spinoff"
            rows.append(dict(id=x["id"],code=x["code"],day=x["day"],factor=x["split_factor"],
                             source=x.get("source"),hold=reason,**candidate))
    return rows


def settlement_signal(text):
    if re.search(r"\b(notes?|interest payment|indenture|bonds?)\b",text,re.I):
        return "debt context"
    if re.search(r"\b(paying agent|transmittal|deposited)\b",text,re.I):
        return "payment process only"
    if re.search(r"\b(paid|payment date|settled)\b",text,re.I):
        return "payment language needs review"
    return "no signal"


def settlements(original,source):
    index={lookup(x):x for x in source["searches"]}
    require(len(index)==len(source["searches"]))
    rows=[]
    for x in original["exits"]:
        evidence=index.pop(lookup(x))
        require(evidence["url"]==x["reference_url"] and
                Decimal(evidence["amount"])==Decimal(x["gross_per_share"]))
        signals=sorted(set(map(settlement_signal,evidence["hits"])))
        rows.append(dict(id=x["id"],code=x["code"],day=x["day"],url=evidence["url"],
                         findings=signals or ["no hit" if evidence["searchable"] else "document unavailable"],
                         settlement=None,available_cash=0))
    require(not index)
    return rows


def coverage(studio,days,baseline):
    fills,end=schedule(days,dict(start=2011,end=2020,frequency="quarterly"))
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(studio.root/"gold.parquet")).create_view("g")
        db.read_parquet(str(studio.root/"US.parquet")).create_view("t")
        require(db.sql("select count(*)=count(distinct (id,i)) from t").fetchone()[0])
        db.execute("create table periods(k int,stop int)")
        db.executemany("insert into periods values (?,?)",list(zip(fills,fills[1:]+[end],strict=True)))
        data=db.sql("""select g.id,k,stop,count(distinct t.i)=stop-k+1 as complete
            from g join periods using(k) left join t on g.id=t.id and t.i between k and stop
            where market='US' and currency='USD' and asset_class='Common Stock'
            and us_member and cash_flag='' group by g.id,k,stop""").fetchall()
    by_id=defaultdict(list)
    quarters=defaultdict(list)
    for key,k,stop,ok in data:
        by_id[key].append(ok)
        quarters[k].append(ok)
    require(set(quarters)==set(fills))
    replay=screen(studio)
    require(replay["snapshot"]==baseline["snapshot"] and
            [x["plan"] for x in replay["rows"]]==[x["plan"] for x in baseline["rows"]])
    require(all(len(x["blockers"])==2 and all(b is None or isinstance(b,str) and b
                for b in x["blockers"]) for x in replay["rows"]))
    complete=sum(not any(x["blockers"]) for x in replay["rows"])
    return dict(quarterly=[dict(start=days[k],eligible=len(quarters[k]),complete=sum(quarters[k]))
                           for k in fills],listings=len(by_id),all_selected_windows_complete=sum(map(all,by_id.values())),
                any_window_complete=sum(map(any,by_id.values())),listing_quarters=len(data),
                complete_listing_quarters=sum(int(x[-1]) for x in data),
                complete_quarters=sum(map(all,quarters.values())),quarters=len(quarters),
                complete_studies=complete,attempts=len(replay["rows"]),
                newly_complete=sum(bool(any(b["blockers"])) and not any(a["blockers"])
                                   for a,b in zip(replay["rows"],baseline["rows"],strict=True)),
                unchanged=replay==baseline)


def run(package,review,calendar,folder):
    checked(folder/"readiness.json",BASE)
    checked(folder/"expansion-input.json",SOURCES)
    checked(package/"execution.json",PARENT)
    meta=json.loads((package/"execution.json").read_bytes())
    scope=meta["markets"]["US"]
    checked(package/"gold.parquet",meta["signals"])
    checked(package/"US.parquet",scope["sha256"])
    original=json.loads((folder/"readiness.json").read_bytes())
    source=json.loads((folder/"expansion-input.json").read_bytes())
    studio=SimpleNamespace(root=package,gold_folder=package,gold_reviewed=review,gold_combined=calendar)
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs=[pool.submit(distributions,original,source),pool.submit(units,original,package,scope["days"]),
              pool.submit(settlements,original,source),pool.submit(coverage,studio,scope["days"],original["strict"])]
        cash,splits,claims,stats=[j.result() for j in jobs]
    report=dict(base=BASE,sources=SOURCES,execution_authorized=False,dividends=cash,
                splits=splits,claims=claims,coverage=stats)
    with NamedTemporaryFile("w",dir=folder,delete=False) as f:
        f.write(json.dumps(report,sort_keys=True,allow_nan=False))
    Path(f.name).replace(folder/"expansion.json")
    print(cash["by_result"],stats)


if __name__=="__main__":
    run(*map(Path,sys.argv[1:]))
