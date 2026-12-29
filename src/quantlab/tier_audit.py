"""Verify tier paths, funding and peer decisions, then compare matched runs."""
import json
from pathlib import Path
import sys

import duckdb
import numpy as np
import pandas as pd

from quantlab.identity_priority import VERIFIED
from quantlab.qualification_policy import BENCHMARKS
from quantlab.qualified_replay import PRIOR, checked, require, json_bytes, publish, snap

LABELS=("control","expanded","reconciled","isolated","strict")


def verify_paths(folder,prior,labels=LABELS):
    runs=pd.read_csv(folder/"runs.csv")
    monthly=pd.read_csv(folder/"monthly.csv")
    blocked=json.loads((folder/"blocked.json").read_bytes())
    keys=["arm","start","scenario"]
    expected=pd.read_csv(prior/"monthly.csv")
    reference=expected[expected.arm=="v1_screen"].set_index(keys[1:]+["period"],verify_integrity=True).growth.sort_index()
    returns=monthly.set_index(keys+["period"],verify_integrity=True).growth.sort_index()
    original=returns.loc["control_3"]
    require(reference.index.equals(original.index) and len(reference)==10080 and
            np.allclose(original,reference,atol=1e-12,rtol=0),"Control path mismatch")
    index=runs.set_index(keys,verify_integrity=True).sort_index()
    missing={(r["arm"],r["start"],r["scenario"]) for r in blocked}
    grid={(label+"_3",year,name) for label in labels for year,name in reference.index.droplevel("period").unique()}
    require(len(grid)==84*len(labels) and len(missing)==len(blocked) and grid-set(index.index)==missing and
            set(index.index)<=grid,"Unexpected missing runs")
    grouped=(returns+1).groupby(level=keys)
    wealth=grouped.prod()*10000
    require(wealth.index.equals(index.index) and np.allclose(wealth,index.wealth,atol=0,rtol=1e-12),
            "Wealth drift")
    require((grouped.size()==(2026-index.index.get_level_values("start"))*12).all() and
            (monthly.period>=1).all() and (monthly.period<=(2026-monthly.start)*12).all(),"Broken periods")
    for name in BENCHMARKS:
        baseline=original.xs(name,level="scenario")
        for label in labels:
            path=returns.loc[label+"_3"].xs(name,level="scenario")
            require(baseline.equals(path),"Benchmark changed")
    return runs,len(monthly),len(blocked)


def audit_orders(base,folder,labels=LABELS,conditions=("true","true","reconciled","reconciled AND NOT peer","strict")):
    with duckdb.connect(config={"threads":2,"memory_limit":"1GB"}) as db:
        db.read_parquet(str(base/"peer-check-v2/verified.parquet")).create_view("peers")
        db.read_parquet(str(folder/"tier_grades.parquet")).create_view("grades")
        require(db.execute("""SELECT count(*)=227323 AND count(DISTINCT (signal,code))=227323
            AND countif(strict AND (NOT reconciled OR cash_convention_days>0 OR peer))=0
            AND countif(research_authorized)=0 FROM grades""").fetchone()[0],"Grade drift")
        results={}
        for label,condition in zip(labels,conditions,strict=True):
            db.read_parquet(str(folder/(label+".parquet"))).create_view("orders",replace=True)
            require(db.execute("""SELECT count(*)=4500 AND bool_and(n=distinct_n AND minimum>0
                AND abs(weight-1)<1e-10) FROM (SELECT scenario,signal,count(*) n,count(DISTINCT code) distinct_n,
                min(weight) minimum,sum(weight) weight FROM orders GROUP BY scenario,signal)""").fetchone()[0],
                "Invalid funding")
            require(db.execute("""SELECT count(*) FROM orders o LEFT JOIN grades g USING(signal,code)
                WHERE g.fill IS NULL OR o.planned<>g.fill OR NOT ("""+condition+")").fetchone()[0]==0,
                "Order outside its tier")
            conflicts=db.execute("""SELECT count(*) FROM peers p JOIN orders a
                ON a.signal=p.signal AND a.code=p.code JOIN orders b
                ON b.signal=p.signal AND b.code=p.peer AND a.scenario=b.scenario
                WHERE p.relative_days>=60""").fetchone()[0]
            require(label=="control" or conflicts==0,"Funded peer pair")
            results[label]=conflicts
        return results


def compare(runs):
    active=runs[~runs.scenario.isin(BENCHMARKS)]
    rows=[]
    for n,label in enumerate(LABELS[1:]):
        current=active[active.arm==label+"_3"]
        for other in dict.fromkeys(("control",LABELS[n])):
            prior=active[active.arm==other+"_3"]
            pairs=current.merge(prior,on=["start","scenario"],suffixes=("","_prior"),validate="one_to_one")
            for r in pairs.itertuples():
                rows.append(dict(arm=label,reference=other,start=r.start,scenario=r.scenario,
                    delta_cagr_bp=10000*(r.cagr-r.cagr_prior),delta_drawdown_pp=100*(r.drawdown-r.drawdown_prior),
                    delta_sharpe=r.sharpe-r.sharpe_prior,delta_wealth=r.wealth-r.wealth_prior))
    return pd.DataFrame(rows)


def run(base,pin,root):
    folder=base/"tiers-v1"
    checked(base/"corrected-grid",PRIOR)
    checked(base/"peer-check-v2",VERIFIED)
    doc=checked(folder,pin)
    require(doc["peer_evidence"]==VERIFIED and doc["prior"]==PRIOR,"Wrong input release")
    runs,months,blocked=verify_paths(folder,base/"corrected-grid")
    conflicts=audit_orders(base,folder)
    pairs=compare(runs)
    pairs.to_csv(root/"paired.csv",index=False)
    table=pairs.groupby(["arm","reference"]).delta_cagr_bp.agg(
        ["count","min","median","mean","max",lambda x:(x.abs()>10).sum()])
    table.columns=["pairs","min_bp","median_bp","mean_bp","max_bp","over_10bp"]
    table.to_csv(root/"comparisons.csv")
    counts=pd.read_csv(folder/"tier_counts.csv").sum(numeric_only=True).to_dict()
    print(conflicts,counts,months,blocked)
    print(table.to_string())
    report=dict(parent=pin,certified=False,conflicts=conflicts,counts=counts,paths=len(runs),months=months,
                blocked=blocked,files={p.name:snap.sha(p) for p in root.iterdir()})
    (root/"summary.json").write_bytes(json_bytes(report))


if __name__=="__main__":
    base,pin,out=sys.argv[1:]
    publish(Path(out),lambda root:run(Path(base),pin,root))
