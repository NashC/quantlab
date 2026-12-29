"""Replay a share-unit change separately from discount-convention eligibility."""
from contextlib import contextmanager
from pathlib import Path
import sys

import duckdb
import numpy as np
import pandas as pd

from quantlab.qualified_replay import checked,publish,require
from quantlab.qualification_policy import BENCHMARKS
from quantlab.share_basis import CASH

BASIS="97524d966317667d759ffe0f88c6a6cbdea193494d5f94658ae8692cc317b965"
SCALE_RUN="4c1d672e1c4cc7216759460a4013a237027fcaf43274d5cf077da1c9c7a1c646"
LABELS=("control","combined","liquidity","discount_hold")


def load(base,days,codes,flags):
    report=checked(base/"share-basis-v1",BASIS)
    require(report["cash"]==CASH,"Dividend release mismatch")
    with duckdb.connect() as db:
        db.read_parquet(str(base/"share-basis-v1/bars.parquet")).create_view("bars")
        rows=db.execute("""SELECT session::VARCHAR,dollar_volume,scale FROM bars
            WHERE code='TVIX' AND scale<>1 ORDER BY session""").fetchall()
        cash=db.execute("""SELECT code,session::VARCHAR FROM bars WHERE status=10 AND
            convention='discount_only' AND cash_reconciled AND session>? AND session<=?""",
            [days[0],days[-1]]).fetchall()
    ix={d:i for i,d in enumerate(days)}
    pos={c:i for i,c in enumerate(codes)}
    pairs={(ix[d]-1,pos[c]) for c,d in cash if d in ix}
    require(pairs==set(zip(*np.where(flags==10))),"Missing convention evidence")
    require(len(rows)==373 and all(s==100 for _,_,s in rows),"Wrong TVIX units")
    return [(ix[d],amount) for d,amount,_ in rows]


@contextmanager
def prices(data,codes,updates):
    # All ordinary split-basis changes leave dollar volume exactly invariant.
    # The TVIX quote-unit repair is distinct because share volume already agrees.
    j=codes.index("TVIX")
    ix=np.array([i for i,_ in updates],dtype=int)
    amounts=np.array([v for _,v in updates])
    require(len(ix)>0 and np.all(np.diff(ix)==1) and ix[0]>0 and
            np.allclose(data["dollars"][ix-1,j]*100,amounts,rtol=1e-12,atol=0),"Invalid turnover basis")
    old=data["dollars"][ix-1,j].copy()
    try:
        data["dollars"][ix-1,j]=amounts
        yield
    finally:
        data["dollars"][ix-1,j]=old


def restrict(flags,ranked):
    return {i:ids[~(flags[i-253:i-1,ids]==10).any(axis=0)] for i,ids in ranked.items()}


def compare(base,root,runs):
    checked(base/"scale-replay-v1",SCALE_RUN)
    prior=pd.read_csv(base/"scale-replay-v1/monthly.csv")
    current=pd.read_csv(root/"monthly.csv")
    keys=["start","scenario","period"]
    ref=prior[prior.arm=="combined_3"].set_index(keys).growth.sort_index()
    new=current[current.arm=="combined_3"].set_index(keys).growth.sort_index()
    require(ref.equals(new),"Return-only baseline changed")
    active=runs[~runs.scenario.isin(BENCHMARKS)]
    paired=active.pivot(index=["start","scenario"],columns="arm",values="cagr")
    require(len(paired)==75 and not paired.isna().any().any(),"Missing comparisons")
    paired["liquidity_delta_bp"]=10000*(paired.liquidity_3-paired.combined_3)
    paired["accept_discount_delta_bp"]=10000*(paired.liquidity_3-paired.discount_hold_3)
    paired.to_csv(root/"paired.csv")
    print(paired.iloc[:,-2:].describe().to_string())


if __name__=="__main__":
    from quantlab.scale_replay import run
    base,study,out=map(Path,sys.argv[1:])
    publish(out,lambda root:run(base,study.resolve(),root,basis=True))
