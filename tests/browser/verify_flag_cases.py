"""Independent frozen-case verification from raw closes and saved action records."""
import json
import sys
from pathlib import Path
from decimal import Decimal as D
from math import prod
import duckdb

root,history,report,out,tape=map(Path,sys.argv[1:])
meta=json.loads((root/"execution.json").read_bytes())
e=json.loads((out/"evidence.json").read_bytes(),parse_float=D)
def identity(p):
    return tuple(p[k] for k in ("market","asset","currency","start"))

r=json.loads(report.read_bytes(),parse_float=D)
pairs={identity(x["plan"]):x["scenarios"]["endpoint"] for x in r["comparisons"]}
review={key for key,p in pairs.items() if all("nav" in a for a in p) and any(a["review"] for a in p)}
assert len(review)==75
for entry in e["case_evidence"]:
    key=identity(entry["plan"])
    review.remove(key)
    legs=pairs[key]
    for group,reason in [("spikes","extreme daily return"),("splits","split review"),("basis","adjusted return mismatch")]:
        assert bool(entry[group])==any(reason in a["review"] for a in legs)
        for market,k,day,*rest in entry[group]:
            assert market==key[0] and any(
                (q["start"]<=day if rest else q["start"]<day) and day<=q["end"] and
                any(h[0]==k for h in q["holdings"]) for a in legs for q in a["path"])
assert not review
with duckdb.connect(config={"threads":2}) as db:
    db.read_parquet(str(root/"gold.parquet")).create_view("gold")
    db.read_parquet(str(tape)).create_view("saved")
    for m,v in db.sql("select distinct market,vintage from gold").fetchall():
        days=meta["markets"][m]["days"]
        folder=history/f"breadth-v{v}"/(m if m!="US" else "")
        ids={r[1] for group in ("spikes","splits","basis") for r in e[group] if r[0]==m}
        if not ids:
            continue
        db.read_parquet(str(folder/"bars-*.parquet"),union_by_name=True).create_view("raw",replace=True)
        raw={(k,i):(D(str(px)),D(str(adj)),D(str(ret)) if ret is not None else None)
             for k,i,px,adj,ret in db.execute("select id,i,px,adj,ret from raw where id in (select unnest(?))",[list(ids)]).fetchall()}
        for market,k,d,move,check in e["spikes"]:
            if market!=m:
                continue
            i=days.index(d)
            assert abs(move)>=D(".2") and abs(raw[k,i][2]-move)<D("1e-10")
            assert abs(raw[k,i][1]/raw[k,i-1][1]-1-check["adjusted_move"])<D("1e-10")
        for market,k,d,kind,info in e["splits"]:
            if market!=m:
                continue
            i=days.index(d)
            a,b=raw[k,i-1],raw[k,i]
            ratio=D(str(db.execute("select amount from read_parquet(?) where id=? and ex_date::date=? and kind='split'",
                         [str(folder/"all_actions.parquet"),k,d]).fetchone()[0]))
            assert abs(b[0]*ratio/a[0]-b[1]/a[1])<D(".001")
            assert abs(1+b[2]-b[1]/a[1])<D(".001")
        for market,k,start,stop,detail in e["basis"]:
            if market!=m:
                continue
            a,b=days.index(start),days.index(stop)
            amounts={i:D(str(x)) for i,x in db.execute(
                "select i,amount from saved where market=? and id=? and i>? and i<=?",[m,k,a,b]).fetchall()}
            alternative=prod(raw[k,i][0]/(raw[k,i-1][0]-amounts[i]) if i in amounts else
                             1+raw[k,i][2] for i in range(a+1,b+1))
            residual=(raw[k,b][1]/raw[k,a][1]/alternative-1)*10000
            assert abs(residual-detail["alternative_residual_bp"])<D("1e-7") and abs(residual)<=1
print("Verified",*(len(e[k]) for k in ("case_evidence","spikes","splits","basis")))
