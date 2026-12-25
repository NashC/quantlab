"""Screen every frozen venue for unexplained low-activity sessions. No inferred holidays."""
import csv
import json
from pathlib import Path
from statistics import median
import sys

import duckdb

from quantlab.gold_lab import checked
from quantlab.gold_universe import PANELS
from quantlab.gold_reviewed import PARENT
from quantlab.gold_requalify import CLOSURES


def panel(history,market):
    if market=="US":
        return history/"breadth-v14"
    version,=[v for v,names in PANELS.items() if market in names.split()]
    return history/f"breadth-v{version}"/market


def screen(counts):
    for i,count in enumerate(counts):
        peers=counts[max(0,i-10):i]+counts[i+1:i+11]
        if len(peers)<10:
            continue
        typical=median(peers)
        if typical>=10 and count<=.05*typical:
            yield i,count,typical


def audit(history,package,out):
    checked(package/"execution.json",PARENT)
    meta=json.loads((package/"execution.json").read_text())
    # BVB 13 Nov 2020 announcement. Reviewed online, no pinned PDF yet.
    bvb={"2020-12-24","2020-12-31"}
    known={d for _,dates in CLOSURES.values() for d in dates}
    with duckdb.connect(config={"threads":2}) as db,(out/"calendar_review.csv").open("w") as f, (
            out/"markets.csv").open("w") as g:
        issues,markets=csv.writer(f),csv.writer(g)
        issues.writerow("market session traded nearby_median finding".split())
        markets.writerow("market sessions flagged".split())
        for market,scope in meta["markets"].items():
            days=scope["days"]
            if days!=sorted(set(days)) or days[-1]>"2020-12-31":
                raise ValueError("Invalid release calendar")
            db.read_parquet(str(panel(history,market)/"bars-*.parquet"),union_by_name=True).create_view("bars",replace=True)
            counts=dict(db.sql("""select i,count(distinct id) from bars where not recovered
                and volume>0 and px>0 and isfinite(px*volume) group by i""").fetchall())
            flags=list(screen([counts.get(i,0) for i in range(len(days))]))
            for i,n,m in flags:
                issues.writerow([market,days[i],n,m,"documented" if market=="PSE" and days[i] in known else "online notice" if market=="RO" and days[i] in bvb else "review"])
            markets.writerow([market,len(days),len(flags)])
            g.flush()


if __name__=="__main__":
    audit(*map(Path,sys.argv[1:]))
