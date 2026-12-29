"""Hold targets fixed and substitute vendor growth on five disputed ex-dates only."""
from contextlib import contextmanager
from pathlib import Path
import sys
import numpy as np
import pandas as pd

from quantlab.basis_audit import REPLAY
from quantlab.basis_replay import load,prices
from quantlab.qualified_replay import checked
from quantlab.scale_replay import (BENCHMARKS,LEDGER,STUDY,c,grid,json_bytes,ledger,load_panel,
    load_peers,publish,require,scale_ledger,snap)

AUDIT="3091e745facd2a0ed6b1516af5266025a06e81d2a6978d8316f7b3d120cc03f6"


@contextmanager
def alternative(data,cells):
    old=[]
    seen=set()
    try:
        for i,j,economic,vendor in cells:
            require(0<=i<data["ret"].shape[0] and 0<=j<data["ret"].shape[1]
                    and (i,j) not in seen,"Invalid or duplicate cash cell")
            seen.add((i,j))
            require(data["event"][i,j] and abs(data["ret"][i,j]-economic)<1e-12 and
                    abs(data["vendor"][i,j]-vendor)<1e-12,"Disputed cash drift")
            old.append((i,j,data["ret"][i,j]))
            data["ret"][i,j]=vendor
        yield
    finally:
        for i,j,r in reversed(old):
            data["ret"][i,j]=r


def run(base,study,root):
    require(study.name==STUDY,"Different study")
    checked(base/"basis-audit-v1",AUDIT)
    checked(base/"basis-replay-v1",REPLAY)
    review=pd.read_csv(base/"basis-audit-v1/review.csv")
    previous=pd.read_csv(base/"basis-replay-v1/monthly.csv")
    previous=previous[previous.arm=="liquidity_3"].set_index(["start","scenario","period"]).growth.sort_index()
    ref,days,cat,codes,data,flags,_,events,mask,_,book=load_panel(base,study)
    updates=load(base,days,codes,flags)
    entries=scale_ledger.read(base/"scale-ledger-v1",LEDGER)
    cells=[(days.index(r.ex_date)-1,codes.index(r.code),r.economic_return,r.vendor_return)
           for r in review.itertuples() if r.held_targets>0]
    require(len(cells)==5,"Unexpected dispute set")
    metrics=[]
    with ledger.checkout(data,days,codes,book), scale_ledger.checkout(data,days,codes,entries),prices(data,codes,updates):
        ranked=c.study.rank_panel(days,codes,data,mask,events)
        byvol={v:c.study.select(days,codes,data,ranked,events,2011,v,"reset") for v in c.FLOORS}
        targets,_=c.portfolios(days,cat,data,byvol,duplicate_bp=3,peers=load_peers(base,days,ranked))
        for year,group in ref["results"].items():
            for name in group:
                y=int(year)
                original,monthly=grid.stats(days,codes,data,targets[name],events,y,None)
                require(np.allclose(previous.loc[y,name].to_numpy(),monthly,atol=1e-12,rtol=0),"Baseline drift")
                with alternative(data,cells):
                    other,path=grid.stats(days,codes,data,targets[name],events,y,None)
                require(np.isclose(10000*np.prod(1+path),other["wealth"],rtol=1e-12,atol=0),"Path mismatch")
                metrics.append(dict(start=y,scenario=name,cagr=original["cagr"],alternative=other["cagr"],
                    delta_bp=10000*(other["cagr"]-original["cagr"]),delta_wealth=other["wealth"]-original["wealth"]))
    runs=pd.DataFrame(metrics)
    require(len(runs)==84,"Incomplete cash replay")
    runs.to_csv(root/"runs.csv",index=False)
    active=runs[~runs.scenario.isin(BENCHMARKS)].delta_bp
    report=dict(parent=AUDIT,baseline=REPLAY,paths=len(runs),events=len(cells),changed=int((active.abs()>1e-7).sum()),
                max_absolute_bp=float(active.abs().max()),certified=False,applied=0,files={"runs.csv":snap.sha(root/"runs.csv")})
    print(report)
    (root/"summary.json").write_bytes(json_bytes(report))


if __name__=="__main__":
    base,study,out=map(Path,sys.argv[1:])
    publish(out,lambda root:run(base,study.resolve(),root))
