"""Replay frozen flat-insert evidence separately from strict Gold."""
from collections import defaultdict
from hashlib import sha256
from datetime import timedelta
import csv
import json
from pathlib import Path
import sys
import duckdb

from quantlab.gold_calendar_screen import panel
from quantlab.gold_lab import checked, fingerprint
from quantlab.gold_exchange_days import confirmed
from quantlab.gold_reviewed import PARENT
from quantlab.gold_scan import scan


def classify(market,prev,day,inserted):
    if not inserted or len(set(inserted))!=len(inserted) or not all(prev<x<day for x in inserted):
        raise ValueError("Invalid insert dates")
    # A single observed placeholder cannot establish a whole multi-day gap.
    interior=[prev+timedelta(days=n) for n in range(1,(day-prev).days)]
    if all(confirmed(market,x) for x in interior):
        return "documented"
    if all(x.isoweekday()>=6 for x in interior):
        return "weekend"
    return "hold"


def repairs(history,package):
    checked(package/"execution.json",PARENT)
    meta=json.loads((package/"execution.json").read_text())
    evidence=history/"breadth-v28/SESSION_RETURNS.csv"
    checked(evidence,"f108393eaf0a702051e1b665cbcb88c53b1cb8516c54c964329494fdbc0bf3cb")
    files=sorted(evidence.parent.glob("*_inserts.csv"))
    manifest="".join(f"{fingerprint(p)}  {p.name}\n" for p in files)
    if sha256(manifest.encode()).hexdigest()!="5dcb6fc1088a8990a0bdfb2c37d77218922bad8b4e386f6ddf3f91e5ad4ab326":
        raise ValueError("Changed source interval evidence")
    with duckdb.connect(config={"threads":2}) as db:
        db.read_csv(str(evidence),header=True).create_view("evidence")
        for market,scope in meta["markets"].items():
            folder=panel(history,market)
            if not db.execute("select count(*) from evidence where market=?",[market]).fetchone()[0]:
                continue
            path=package/(market+".parquet")
            checked(path,scope["sha256"])
            db.read_parquet(str(path)).create_view("tape",replace=True)
            db.read_parquet(str(folder/"bars-*.parquet"),union_by_name=True).create_view("bars",replace=True)
            db.read_parquet(str(folder/"all_actions.parquet")).create_view("actions",replace=True)
            db.read_csv(str(history/"breadth-v28"/(market+"_inserts.csv")),header=True).create_view("inserts",replace=True)
            rows=db.execute("""with evidence_dates as (
                select id, next_session, "prior" as left_day, list(closed order by closed) inserted
                from inserts where market=? group by all)
                select e.id,e.i,e.next_session,d.left_day,d.inserted,b.px/p.px-1
                from evidence e join evidence_dates d using(id,next_session)
                join tape t on t.id=e.id and t.i=e.i-1
                join bars p on p.id=e.id and p.i=e.i-1 and p.px=t.px
                join bars b on b.id=e.id and b.i=e.i
                where e.market=? and b.status=3 and p.status=9 and not b.recovered and not p.recovered
                and not b.unmatched and not p.unmatched and b.volume>0 and p.volume>0
                and isfinite(b.px*b.volume) and isfinite(p.px*p.volume)
                and b.adj>0 and p.adj>0 and b.px/p.px>.5 and b.px/p.px<2
                and abs(b.px/p.px-1-e.ret)<1e-12 and abs(b.px/p.px-b.adj/p.adj)<=.0001
                and not exists (select 1 from actions a where a.id=e.id and a.ex_date>d.left_day
                                and a.ex_date<=d.next_session)
                qualify count(*) over(partition by e.id,e.i)=1""",[market,market]).fetchall()
            days=scope["days"]
            for key,i,day,prev,inserted,ret in sorted(rows):
                if not (0<i<len(days) and [str(prev),str(day)]==days[i-1:i+1] and all(prev<x<day for x in inserted)):
                    raise ValueError("Inconsistent interval")
                method=classify(market,prev,day,inserted)
                yield market,key,i,day,method,ret


def replay(history,package,baseline,out):
    checked(baseline,"a8f8d7c6e4a059211c69588b746322ee13acc04377bde2156b694bd286329a5b")
    out.mkdir(mode=0o700,exist_ok=True)
    marks=defaultdict(dict)
    with (out/"returns.csv").open("w") as f:
        w=csv.writer(f)
        w.writerow("market id session_index date basis economic_return".split())
        for m,key,i,d,method,ret in repairs(history,package):
            w.writerow([m,key,i,d,method,ret])
            if method=='documented':
                marks[m][key,i]=ret
    scan(package,out,supplements=marks)
    with baseline.open() as a,(out/"supplement_trials.csv").open() as b,(out/"changed_trials.csv").open("w") as f:
        w=csv.writer(f)
        fields="market asset currency year frequency rule".split()
        w.writerow(fields+["previous_symbol","previous_day","result","symbol","day"])
        for x,y in zip(csv.DictReader(a),csv.DictReader(b),strict=True):
            if any(x[k]!=y[k] for k in fields):
                raise ValueError("Unmatched trial")
            if any(x[k]!=y[k] for k in ("status","day","id")):
                if x["status"]!="mark":
                    raise ValueError("Unexpected change")
                w.writerow([x[k] for k in fields]+[x["code"],x["day"],y["status"],y["code"],y["day"]])


if __name__=="__main__":
    replay(*map(Path,sys.argv[1:]))
