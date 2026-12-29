"""Retrospective eligibility sensitivity. Identity flags use the frozen directory."""
from collections import defaultdict
import csv
import json
from pathlib import Path
import sys

import duckdb
import numpy as np

from quantlab.qualified_replay import (BOOK, PRIOR, c, checked, grid, inputs, json_bytes,
                                        ledger, overlay, publish, replay, require, snap)

QUAL="0e5ffb343681b3e1ca5e9986af9e53f063c24d9824a707e224d85c40a6577d0c"
BENCHMARKS=("SPY","QQQ","diversified")


def restrict(days,codes,ranks,allowed):
    require(len(ranks)==len(allowed) and {days[i-1] for i in ranks}==set(allowed),"Signal calendar mismatch")
    return {i:np.array([j for j in ids if codes[j] in allowed[days[i-1]]],dtype=int)
            for i,ids in ranks.items()}


def run(base,folder,root):
    key=folder.name
    snap.verify(folder,key)
    ref=json.loads((folder/"replay.json").read_bytes())
    q=base/"qualification-v3"
    meta=checked(q,QUAL)
    require(meta["etfs"]["pass_changes"]==0,"Different qualification")
    strict=defaultdict(set)
    broad=defaultdict(set)
    with duckdb.connect() as db:
        for d,code in db.execute("""SELECT signal::VARCHAR,code FROM read_parquet(?)
                WHERE overlay_pass AND base_pass""",[str(q/"etf-windows.parquet")]).fetchall():
            strict[d].add(code)
        for d,code in db.execute("""SELECT signal::VARCHAR,code FROM read_parquet(?)
                WHERE identity_screen='no_flag' AND overlay IN ('consistent','sensitive')""",
                [str(q/"etf-windows.parquet")]).fetchall():
            broad[d].add(code)
        clear={r[0] for r in db.execute("""SELECT DISTINCT code FROM read_parquet(?)
                WHERE identity_screen='no_flag'""",[str(q/"etf-windows.parquet")]).fetchall()}
    require(len(strict)==180 and sum(map(len,strict.values()))==meta["etfs"]["overlay_pass"],"Incomplete grid")
    days,codes,data,cat,mask,events,cols,revised=inputs(base,folder,ref)
    overlay(data,cols,revised)
    checked(base/"corrected-grid",PRIOR)
    with (base/"corrected-grid/runs.csv").open() as f:
        prior={(int(r["duplicate_bp"]),int(r["start"]),r["scenario"]):r for r in csv.DictReader(f)
               if r["version"]=="1"}
    book=ledger.read(base/"versioned",BOOK,1,key)
    summary,output,monthly,differences,targets={},{},[],{},[]
    with ledger.checkout(data,days,codes,book):
        ranked=c.study.rank_panel(days,codes,data,mask,events)
        for label,allowed in (("control",None),("identity",{d:clear for d in strict}),("broad",broad),("strict",strict)):
            candidates=ranked if allowed is None else restrict(days,codes,ranked,allowed)
            byvol={m:c.study.select(days,codes,data,candidates,events,2011,m,"reset") for m in c.FLOORS}
            for bp in (0,3):
                arm=label+"_"+str(bp)
                models,audit=c.portfolios(days,cat,data,byvol,duplicate_bp=bp or None)
                if label=="control":
                    output[bp]=models
                changes={n:{days[i]:v for i,t in schedule.items()
                            if (v:=replay.difference(output[bp][n][i],t,codes))}
                         for n,schedule in models.items()}
                differences[arm]=dict(orders=changes,audit=audit)
                batch=[]
                for y,scenarios in ref["results"].items():
                    year=int(y)
                    for n in scenarios:
                        if allowed is not None and n not in BENCHMARKS:
                            require(all(codes[j] in allowed[days[i-1]] for i,t in models[n].items() for j in t),
                                    "Disallowed holding")
                        vals,returns=grid.stats(days,codes,data,models[n],events,year,None)
                        orig=prior[bp,year,n]
                        if label=="control" or n in BENCHMARKS:
                            require(all(abs(v-float(orig[k]))<1e-9 for k,v in vals.items()),"Control mismatch")
                        num=sum(int(d[:4])>=year for d in changes[n])
                        r=dict(arm=arm,start=year,scenario=n,changed_months=num,**vals,
                               **{"delta_"+k:v-float(orig[k]) for k,v in vals.items()})
                        r["delta_cagr_bp"]=10000*r["delta_cagr"]
                        batch.append(r)
                        monthly.extend(dict(arm=arm,start=year,scenario=n,period=i+1,growth=float(v))
                                       for i,v in enumerate(returns))
                targets.extend(batch)
                active=[r for r in batch if r["scenario"] not in BENCHMARKS]
                summary[arm]=dict(**grid.describe(active),positive=int(sum(r["delta_cagr_bp"]>1e-7 for r in active)),
                    median_bp=float(np.median([r["delta_cagr_bp"] for r in active])),duplicate_events=len(audit))
                print(arm,summary[arm],flush=True)
    require(len(targets)==672,"Incomplete grid")
    replay.write_csv(root/"runs.csv",targets)
    replay.write_csv(root/"monthly.csv",monthly)
    (root/"changes.json").write_bytes(json_bytes(differences))
    (root/"summary.json").write_bytes(json_bytes(dict(snapshot=key,qualification=QUAL,ledger=BOOK,
        prior=PRIOR,certified=False,active=summary,files={p.name:snap.sha(p) for p in root.iterdir()})))


if __name__=="__main__":
    base,folder,out=map(Path,sys.argv[1:])
    publish(out,lambda root:run(base,folder.resolve(),root))
