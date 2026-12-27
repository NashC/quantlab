"""Reconcile archived cash conventions only for flagged, completed holdings."""
import json
from decimal import Decimal as D
from pathlib import Path
import sys
import duckdb

from quantlab.gold_distribution_grid import EVENTS, marks
from quantlab.gold_endpoint_accounts import check_inputs
from quantlab.gold_lab import checked
from quantlab.gold_reviewed import PARENT,TAPE
from quantlab.historian import require


def reconcile(multiple, adjusted, dividends):
    require(multiple>0 and adjusted>0, "Invalid holding multiple")
    alternative=multiple
    for prev,end,cash in dividends:
        require(prev>cash>0 and end>0, "Invalid cash")
        alternative*=end*prev/((prev-cash)*(end+cash))
    residual=(adjusted/alternative-1)*10000
    return dict(original_bp=float((adjusted/multiple-1)*10000),residual_bp=float(residual),
                explained=bool(dividends) and abs(residual)<=1,issuer_review=True)


def run(root,history,report,events,tape,out):
    checked(report,"69d0a741b943600b50dacf9ae04da1eb8f3b5f0d3c0bd89e536fe9e92c46350a")
    checked(root/"execution.json",PARENT)
    meta=json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    checked(events,EVENTS)
    checked(tape,TAPE)
    flagged={}
    for row in json.loads(report.read_bytes(),parse_float=D)["comparisons"]:
        legs=row["scenarios"]["endpoint"]
        if any("block" in leg for leg in legs):
            continue
        for leg,flags in zip(legs,row["flags"],strict=True):
            for f in flags:
                if "adjusted return mismatch" not in f["flags"]:
                    continue
                key=(row["plan"]["market"],f["id"],f["start"],f["end"])
                (multiple,)= [mult for q in leg["path"] if (q["start"],q["end"])==key[2:]
                             for k,route,mult in q["holdings"] if k==key[1] and route=="archive"]
                require(flagged.setdefault(key,multiple)==multiple,"Leg disagreement")
    results=[]
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        db.read_csv(str(events),header=True).create_view("events")
        db.read_parquet(str(tape)).create_view("saved")
        folders=check_inputs(db,history)
        for (market,k,start,end),multiple in sorted(flagged.items()):
            days=meta["markets"][market]["days"]
            a,b=days.index(start),days.index(end)
            folder=folders.get(market,history/"breadth-v14")
            db.read_parquet(str(folder/"bars-*.parquet"),union_by_name=True).create_view("raw",replace=True)
            rows=db.execute("select i,px,adj from raw where id=? and i between ? and ? order by i",
                            [k,a,b]).fetchall()
            require([x[0] for x in rows]==list(range(a,b+1)), "Ambiguous or missing interval price")
            left,right=rows[0][2],rows[-1][2]
            archive=marks(db,market,days)["archive"]
            cash=[(i,*map(lambda x:D(str(x)),vals)) for i,*vals in db.execute("""
                select i,prior_px,px,amount from saved where market=? and id=? and i>? and i<=?
                order by i""",[market,k,a,b]).fetchall() if (k,i) in archive]
            require(len(cash)==len({x[0] for x in cash}),"Duplicate payment")
            checked(root/f"{market}.parquet",meta["markets"][market]["sha256"])
            strict=db.execute("select i from read_parquet(?) where id=? and i>? and i<=?",
                              [str(root/f"{market}.parquet"),k,a,b]).fetchall()
            require(sorted([i for i, in strict]+[x[0] for x in cash])==list(range(a+1,b+1)),
                    "Dividend overlaps strict mark or leaves a gap")
            for i,prev,close,_ in cash:
                require((prev,close)==(D(str(rows[i-a-1][1])),D(str(rows[i-a][1]))),
                        "Dividend prices disagree with raw observations")
            info=reconcile(multiple,D(str(right))/D(str(left)),[x[1:] for x in cash])
            require(abs(info["original_bp"])>10,"Flag not reproduced")
            results.append(dict(market=market,id=k,start=start,end=end,days=[days[x[0]] for x in cash],**info))
    with out.open("x") as stream:
        json.dump(results,stream,indent=2,allow_nan=False)
    print(len(results),sum(x["explained"] for x in results),max(abs(x["residual_bp"]) for x in results))


if __name__=="__main__":
    run(*map(Path,sys.argv[1:]))
