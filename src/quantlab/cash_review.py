"""Audit ambiguous cash matches and substitution effects without changing targets."""
from pathlib import Path
import sys

import duckdb
import numpy as np
import pandas as pd

from quantlab.basis_replay import CASH, load, prices
from quantlab.cash_sensitivity import AUDIT, REPLAY, alternative, checked
from quantlab.scale_replay import (BENCHMARKS, LEDGER, STUDY, c, grid, json_bytes, ledger,
    load_panel, load_peers, publish, require, scale_ledger, snap)

IMPACT = "49ace9483e14cc520b8d2d4d821bf327b26162e15f0e4ff79fd3ad88109473b5"


def classify(base, root):
    with duckdb.connect() as db:
        db.read_parquet(str(base/"dividend-v1/events.parquet")).create_view("events")
        frame = db.execute("""
            SELECT code, ex_date::VARCHAR AS day, reinvested-1 AS economic,
                   observed-1 AS vendor, raw_fit, alt_reinvest_fit OR alt_discount_fit AS alt_fit,
                   research_return IS NULL AS disputed, finding
            FROM events WHERE scope='traded' AND market='US' AND asset_class='ETF'
              AND currency='USD' ORDER BY code, ex_date""").fetchdf()
    require(len(frame)==190153 and not frame.duplicated(["code","day"]).any(), "Cash key drift")
    ambiguous = frame[~frame.disputed & (frame.raw_fit | frame.alt_fit)]
    require(len(ambiguous)==2305 and set(ambiguous.finding)=={"both"}, "Ambiguity drift")
    ambiguous.to_csv(root/"nonunique.csv", index=False)
    return frame[frame.disputed], ambiguous


def cells(frame, days, codes):
    ix = {d:i for i,d in enumerate(days)}
    pos = {code:j for j,code in enumerate(codes)}
    return [(ix[r.day]-1, pos[r.code], r.economic, r.vendor) for r in frame.itertuples()
            if ix.get(r.day,0)>0 and r.code in pos]


def verify_path(metrics, path):
    require(np.isfinite(path).all() and np.all(path > -1) and
            np.isclose(10000*np.prod(1+path), metrics["wealth"], rtol=1e-12, atol=0),
            "Invalid monthly path")


def run(base, study, root):
    pins = {"dividend-v1":CASH, "basis-audit-v1":AUDIT, "basis-replay-v1":REPLAY,
            "cash-impact-v1":IMPACT}
    for name,pin in pins.items():
        checked(base/name,pin)
    require(study.name==STUDY, "Different study")
    disputed, ambiguous = classify(base, root)
    review = pd.read_csv(base/"basis-audit-v1/review.csv")
    matched = disputed.merge(review, left_on=["code","day"], right_on=["code","ex_date"],
                             validate="one_to_one")
    require(len(matched)==len(review)==len(disputed)==2769, "Dispute set drift")
    ref,days,cat,codes,data,flags,_,events,mask,_,book = load_panel(base,study)
    planned = cells(matched[matched.held_targets>0],days,codes)
    all_disputes = cells(disputed,days,codes)
    ties = cells(ambiguous,days,codes)
    require(len(planned)==5, "Exposure drift")
    print("Panel counts",len(all_disputes),len(ties),flush=True)
    updates = load(base,days,codes,flags)
    entries = scale_ledger.read(base/"scale-ledger-v1",LEDGER)
    prior = pd.read_csv(base/"cash-impact-v1/runs.csv").set_index(["start","scenario"])
    monthly = pd.read_csv(base/"basis-replay-v1/monthly.csv")
    monthly = monthly[monthly.arm=="liquidity_3"].set_index(["start","scenario","period"]).growth.sort_index()
    records = []
    with ledger.checkout(data,days,codes,book), scale_ledger.checkout(data,days,codes,entries), prices(data,codes,updates):
        ranked = c.study.rank_panel(days,codes,data,mask,events)
        byvol = {v:c.study.select(days,codes,data,ranked,events,2011,v,"reset") for v in c.FLOORS}
        targets,_ = c.portfolios(days,cat,data,byvol,duplicate_bp=3,peers=load_peers(base,days,ranked))
        paths = {}
        control = {}
        for label, group in [("baseline",[]), ("planned",planned), ("disputed",all_disputes),
                             ("nonunique",ties), ("joint",all_disputes+ties)]:
            with alternative(data,group):
                for year,names in ref["results"].items():
                    y = int(year)
                    for name in names:
                        metrics,path = grid.stats(days,codes,data,targets[name],events,y,None)
                        verify_path(metrics,path)
                        if label=="baseline":
                            control[y,name] = metrics["cagr"]
                            require(np.allclose(path,monthly.loc[y,name].to_numpy(),atol=1e-12,rtol=0),
                                    "Monthly control drift")
                        if label=="planned":
                            require(abs(metrics["cagr"]-prior.loc[(y,name),"alternative"])<1e-12,
                                    "Prior cash sensitivity drift")
                            paths[y,name] = path.copy()
                        if label=="disputed":
                            require(np.array_equal(paths[y,name],path), "Missed exposure in planned screen")
                        records.append(dict(start=y,scenario=name,arm=label,cagr=metrics["cagr"],
                            delta_bp=10000*(metrics["cagr"]-control[y,name])))
            print(label,flush=True)
    runs = pd.DataFrame(records)
    require(len(runs)==420 and not runs.duplicated(["start","scenario","arm"]).any(), "Incomplete replay")
    runs.to_csv(root/"runs.csv",index=False)
    active = runs[~runs.scenario.isin(BENCHMARKS)]
    stats = {arm:dict(changed=int((g.delta_bp.abs()>1e-7).sum()),max_bp=float(g.delta_bp.abs().max()))
             for arm,g in active.groupby("arm")}
    print(stats)
    report = dict(parents=pins,paths=len(runs),panel_disputes=len(all_disputes),panel_ties=len(ties),
                  raw=int(ambiguous.raw_fit.sum()),alternate=int(ambiguous.alt_fit.sum()),union=len(ambiguous),
                  stats=stats,certified=False,applied=0,files={p.name:snap.sha(p) for p in root.iterdir()})
    (root/"summary.json").write_bytes(json_bytes(report))


if __name__=="__main__":
    base,study,out = map(Path,sys.argv[1:])
    publish(out,lambda root:run(base,study.resolve(),root))
