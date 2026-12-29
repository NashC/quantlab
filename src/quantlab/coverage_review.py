"""Review selected price windows, including the warmup omitted by source-check."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
from decimal import Decimal
import io
import json
from pathlib import Path
import sqlite3

from quantlab import archive_catalog, ief_evidence, quality_snapshot, rotation_dates
from quantlab import source_crosscheck as check, world_trade_dates as dates
from quantlab.codec import digest, json_bytes
from quantlab.historian import require


def windows(indices, planned, signal, fill, stop, passive, filled):
    i = indices[planned]
    require(i >= 253 and indices[signal] == i-1 and i <= indices[fill] <= indices[stop],
            "Invalid target dates")
    if not passive:
        yield range(i-253, i)
    if filled:
        yield range(indices[fill], indices[stop]+1)


def spans(days, indices):
    start = end = None
    for i in sorted(indices):
        if end is not None and i != end+1:
            yield days[start], days[end], end-start+1
            start = None
        if start is None:
            start = i
        end = i
    if start is not None:
        yield days[start], days[end], end-start+1


def demand(source, days):
    index = {d:i for i,d in enumerate(days)}
    runs = json.loads((source/"replay.json").read_bytes())["results"]["2011"]
    sales = {(name,c):d for name,r in runs.items()
             for d,c,why in r["exceptions"] if why=="announced_sale"}
    active = defaultdict(set)
    count, recent = Counter(), Counter()
    with closing(sqlite3.connect(":memory:")) as db:
        for schema,file in (("life","lifecycle"),("q","qualification"),("r","replay")):
            db.execute(f"ATTACH ? AS {schema}", ((source/(file+".sqlite")).as_uri()+"?mode=ro",))
        db.execute("PRAGMA query_only=ON")
        names = {c:(sid,isin,identity,n) for c,sid,isin,identity,n in db.execute("""
            SELECT code,security_id,isin,identity,targets FROM q.instruments
            JOIN life.directory USING(code) WHERE targets>0""")}
        for name,c,planned,signal,fill,filled,stop,status in db.execute("""
            SELECT scenario,code,planned,signal,fill,filled,through,status FROM r.targets
            JOIN life.holdings USING(scenario,code,fill)"""):
            require((status=="unfilled")== (not filled),"Inconsistent fill")
            if status=="sale_before_exit":
                require(sales[name,c]<stop,"Invalid sale")
                stop = sales[name,c]
            for period in windows(index,planned,signal,fill,stop,name in {"SPY","QQQ"},filled):
                active[c].update(period)
            count[c] += 1
            recent[c] += int(planned >= "2021-01-01")
        require(count=={k:v[-1] for k,v in names.items()} and
                sum(count.values())==db.execute("SELECT count(*) FROM r.targets").fetchone()[0],
                "Incomplete target join")
    return names, active, recent


def compare(home, days, prior):
    _, refs = check.references(home)
    with archive_catalog.verified_snapshot(dates.DEFAULT_DATABASE,dates.DEFAULT_QUALITY) as (db,(cp,_)):
        require(cp==prior["checkpoint"],"Archive changed")
        books = check.pull(db,days)
    checked, conflicts, warmup = {}, {}, {}
    for code,(pins,reference) in refs.items():
        book = books[code]
        saved = prior["funds"][code]
        require(saved["price_sources"]==pins and saved["receipts"]==book["receipts"],
                "Source mismatch")
        primary = book["price"]
        first = days.index(prior["first"])
        require(check.price(days[first:],primary,reference)==saved["price"],"Different source replay")
        warmup[code] = check.price(days[:first],primary,reference)
        result = check.price(days,primary,reference)
        missing = set(result["missing_reference"]+result["missing_archive"])
        checked[code] = {i for i,d in enumerate(days) if d not in missing}
        conflicts[code] = {days.index(g["date"]) for g in result["conflicts"]}
    # This Yahoo archive is a conditional control only. Do not add it to coverage.
    raw = (home/"history/independent-closes-p12-20261213/IEF.csv").read_bytes()
    public = ief_evidence._public(raw)
    prices = {r["Date"]:Decimal(public[r["Date"]]["close"])
              for r in csv.DictReader(io.StringIO(raw.decode())) if int(r["Volume"])>0}
    controls = check.price([d for d in days if d<=max(public)],books["IEF"]["price"],prices)
    controls.update(sha256=digest(raw),through=max(public),basis="split-adjusted control only")
    return checked, conflicts, warmup, controls


def audit(source,key,home):
    quality_snapshot.verify(source,key)
    days = rotation_dates.sessions(dict(start_year=2011,end_year=2025))
    names,active,recent = demand(source,days)
    prior = json.loads((source/"source-check.json").read_bytes())
    checked,conflicts,warmup,controls = compare(home,days,prior)
    rows, requests = [], []
    for c,(sid,isin,identity,count) in names.items():
        needed = active[c]
        missing = needed-checked.get(c,set())
        gaps = needed & conflicts.get(c,set())
        row = dict(code=c,security_id=sid,isin=isin,identity=identity,targets=count,
                   targets_since_2021=recent[c],required=len(needed),compared=len(needed)-len(missing),
                   missing=len(missing),conflicting=len(gaps))
        rows.append(row)
        for reason,indices in (("acquire",missing),("adjudicate",gaps)):
            for first,last,n in spans(days,indices):
                requests.append(dict(code=c,security_id=sid,isin=isin,identity=identity,reason=reason,
                                     first=first,through=last,sessions=n,targets=count))
    for table in (rows,requests):
        table.sort(key=lambda r:(-r["targets"],r["code"]))
    quality_snapshot.verify(source,key)
    summary = dict(schema=1,snapshot=key,selected=len(rows),symbols_compared=sum(bool(r["compared"]) for r in rows),
                   symbols_missing=sum(bool(r["missing"]) for r in rows),
                   totals={k:sum(r[k] for r in rows) for k in ("targets","required","compared","missing","conflicting")},
                   warmup=warmup,ief_control=controls,upstream_independence_verified=False,certified=False)
    return rows,requests,summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("key")
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    rows,requests,summary = audit(args.source.resolve(),args.key,quality_snapshot.HOME)
    root = quality_snapshot.destination(args.output)
    for filename,table in (("selected.csv",rows),("requests.csv",requests)):
        with (root/filename).open("x",newline="") as stream:
            writer = csv.DictWriter(stream,fieldnames=list(table[0]))
            writer.writeheader()
            writer.writerows(table)
        summary[filename] = quality_snapshot.sha(root/filename)
    with (root/"coverage.json").open("xb") as stream:
        stream.write(json_bytes(summary))


if __name__=="__main__":
    main()
