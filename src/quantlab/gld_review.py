"""Reprice the frozen 84-run grid at sponsor closes as an offline sensitivity."""
import argparse
from collections import Counter
from decimal import Decimal
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

import numpy as np

from quantlab import concentration_study as c, quality_snapshot, source_crosscheck
from quantlab.codec import digest, json_bytes
from quantlab.historian import require


def replace(data, j, i, old, new):
    """Reprice both legs of an action-free return. Never mix two adjustment bases."""
    close = data["close"][:,j]
    require(0<i<len(close)-1 and old==close[i] and np.isfinite(new) and new>0
            and not data["event"][i-1:i+1,j].any(), "Incompatible GLD quote")
    data["dollars"][i-1,j] *= new/old
    close[i] = new
    data["adj"][i,j] = new
    for key in ("ret","discount","vendor"):
        data[key][i-1:i+1,j] = close[i:i+2]/close[i-1:i+1]-1


def stats(days,codes,data,targets,events,year,reference=None):
    result,log = c.simulate(days,codes,data,targets,events,year)
    if reference is not None:
        require(result==reference,"Control failed to reproduce frozen study")
    values = np.array([10000]+[r[1] for r in log[1:]]+[result["ending_wealth"]])
    monthly = values[1:]/values[:-1]-1
    return dict(ending_wealth=result["ending_wealth"],cagr=result["cagr"],
                drawdown=result["rebalance_drawdown"],cost=result["cost"],
                sharpe=float(monthly.mean()/monthly.std(ddof=1)*np.sqrt(12)))


def delta(a,b):
    return {k:b[k]-v for k,v in a.items()}


def grid(days,codes,data,cat,mask,events):
    ranked = c.study.rank_panel(days,codes,data,mask,events)
    byvol = {m:c.study.select(days,codes,data,ranked,events,2011,m,"reset") for m in c.FLOORS}
    return dict(c.experiments(days,cat,data,byvol))


def same_etf_inputs(db,original,current):
    """Accept appended non-ETF feeds only after checking the entire original receipt prefix."""
    if original==current:
        return True
    from quantlab import world_quality
    n=original["responses"]
    require(current["responses"]>n and all(original[k]==current[k] for k in
            ("schema","screen_version","vintage")), "Different projection")
    require(world_quality.receipt_lineage(db,through=n)[0]==original["receipt_lineage_sha256"],
            "Changed receipt prefix")
    require(db.execute("""SELECT count(*) FROM receipts r WHERE id>? AND market='US'
        AND (kind IN ('active','delisted') OR code IN
          (SELECT code FROM listings WHERE market='US' AND asset_class='ETF' AND addressable))""",
        [n]).fetchone()[0]==0,"US ETF inputs changed")
    return True


def study_inputs(folder,replay,cross,*,allow_unrelated_append=False):
    saved = c.archive_matrix._get(c.DEFAULT_ROOT/"archive-runs",c.study.RECEIPTS[2011])
    packet,_ = c.archive_matrix._load(c.DEFAULT_ROOT/"archive-matrices",saved["plan"]["matrix"])
    days = packet["days"]
    meta,cat = c.archive_catalog._read(folder,replay["catalog"])
    with c.archive_catalog.verified_snapshot(c.roll.dates.DEFAULT_DATABASE,c.roll.dates.DEFAULT_QUALITY) as (db,(check,rows)):
        codes = [r["code"] for r in rows]
        if allow_unrelated_append and check!=meta["checkpoint"]:
            same_etf_inputs(db,meta["checkpoint"],check)
            check=meta["checkpoint"]
        require(check==meta["checkpoint"]==replay["checkpoint"]==cross["checkpoint"]
                and packet["source"]==dict(checkpoint=check,pin=None)
                and codes==sorted(set(codes))==[r["code"] for r in cat],"Different source")
        data = c.roll.extract(db,days,codes,liquidity=True)
    directory = dict(zip(codes,rows))
    events = {e.code:e for e in c.register() if c.linkage(e,directory)=="matched"}
    counts = Counter(r["isin"] for r in rows if r["identities"]==1)
    mask = np.array([c.archive_qualification._blocked(dict(r,observed=len(days)),counts,days) is None
                     for r in rows])
    return days,codes,data,cat,mask,events


def run(folder,key,*,warmup=False):
    quality_snapshot.verify(folder,key)
    cross = json.loads((folder/"source-check.json").read_bytes())
    replay = json.loads((folder/"replay.json").read_bytes())
    panel = cross["funds"]["GLD"]
    require(panel["price_sources"]==[source_crosscheck.GLD]
            and panel["price"]["checked"]==panel["price"]["expected"]
            and panel["dividends"]["complete"] and all(not panel[k]["unverified_events"] and not panel[k]["checked"] for k in ("splits","dividends")),
            "Expected complete, action-free GLD series")
    days,codes,data,cat,mask,events = study_inputs(folder,replay,cross)
    j = codes.index("GLD")
    require(not data["event"][:,j].any() and np.array_equal(data["close"][:,j],data["adj"][:,j]),
            "GLD has adjustments")
    original = grid(days,codes,data,cat,mask,events)
    runs = {}
    for year,results in replay["results"].items():
        require(original.keys()==results.keys(),"Different scenario grid")
        for name,ref in results.items():
            baseline = stats(days,codes,data,original[name],events,int(year),ref)
            runs[year+"/"+name] = dict(control=baseline,marks=[])
    require(len(runs)==84,"Expected 84 controls")
    db = sqlite3.connect((folder/"qualification.sqlite").as_uri()+"?mode=ro&immutable=1",uri=True)
    try:
        marks = set(db.execute("""SELECT DISTINCT name,session FROM overlap
                                  WHERE code='GLD' AND field='price' AND at_mark=1"""))
    finally:
        db.close()
    changes = sorted(panel["price"]["conflicts"],key=lambda r:r["date"])
    if warmup:
        workbook = source_crosscheck._read(quality_snapshot.HOME/"history/prices-20261212-8696b74/GLD.xlsx")
        require(digest(workbook)==source_crosscheck.GLD,"Unverified sponsor workbook")
        reference = {r["date"]:Decimal(r["close"]) for r in source_crosscheck.gld_prices(workbook)
                     if Decimal(r["volume"])>0}
        prior = days[:days.index(cross["first"])]
        require(len(prior)==253,"Unexpected warmup")
        quotes = {d:Decimal(str(data["close"][i,j])) for i,d in enumerate(prior)}
        extra = source_crosscheck.price(prior,quotes,reference)
        require(extra["checked"]==len(prior),"Missing warmup quote")
        changes = extra["conflicts"]+changes
    for item in changes:
        d = item["date"]
        replace(data,j,days.index(d),float(item["archive"]),float(item["reference"]))
        for name,session in sorted(marks):
            if d!=session:
                continue
            for year in replay["results"]:
                if year>d[:4]:
                    continue
                row = runs[year+"/"+name]
                result = stats(days,codes,data,original[name],events,int(year))
                prior = row["marks"][-1]["after"] if row["marks"] else row["control"]
                row["marks"].append(dict(session=d,after=result,delta=delta(prior,result)))
    alternative = grid(days,codes,data,cat,mask,events)
    for keyname,row in runs.items():
        year,name = keyname.split("/")
        fixed = stats(days,codes,data,original[name],events,int(year))
        prior = row["marks"][-1]["after"] if row["marks"] else row["control"]
        require(all(abs(v)<1e-7 for v in delta(prior,fixed).values()),"Unattributed price effect")
        result = stats(days,codes,data,alternative[name],events,int(year))
        changes_by_day = [days[i] for i,t in original[name].items()
                          if year<=days[i][:4] and t!=alternative[name][i]]
        row.update(sponsor=result,orders_changed=changes_by_day,
                   selection_delta=delta(fixed,result),total_delta=delta(row["control"],result))
    quality_snapshot.verify(folder,key)
    return dict(schema=1,release=key,sponsor_sha256=source_crosscheck.GLD,
                alternative_closes=changes,mark_sessions=sorted({d for n,d in marks}),
                runs=runs,certified=False,research_authorized=False)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release",type=Path)
    parser.add_argument("key")
    parser.add_argument("output",type=Path)
    parser.add_argument("--warmup",action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    root = quality_snapshot.destination(args.output)
    report = run(args.release.resolve(),args.key,warmup=args.warmup)
    content = json_bytes(report)
    with TemporaryDirectory(dir=root) as tmp:
        path = Path(tmp)/"gld.json"
        path.write_bytes(content)
        os.link(path,root/"gld.json")
    print(digest(content))
