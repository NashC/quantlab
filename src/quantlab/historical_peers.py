"""Signal-date EODHD quote conflicts. No inference of issuer or ticker ownership."""
from pathlib import Path
import sys

import numpy as np
import pandas as pd

from quantlab import canonical_increment as inc, rotation_dates
from quantlab.canonical_backtest import INPUTS, checked, json_bytes, publish, require, snap
from quantlab.identity_calendar import DATED
from quantlab.universe_returns import export

CALENDAR="d51d2d1b41087d20c5031467700268a21553c31d2cb1e3dab9cf09a5431e88ad"
EPS=.00500000001


def pairs(x, etf):
    """Find all 60/63 close matches. At least one of four disjoint triples must agree."""
    require(x.shape==(63,len(etf)), "Expected a 63-session window")
    valid=np.isfinite(x)&(x>0)
    ids=np.flatnonzero(valid.sum(axis=0)>=60)
    possible=set()
    for i in (0,20,40,60):
        pool=ids[valid[i:i+3,ids].all(axis=0)]
        ordered=pool[np.argsort(x[i,pool])]
        keys=x[i,ordered]
        targets=pool[etf[pool]]
        p=x[i,targets]
        lo=np.searchsorted(keys,np.nextafter(p-EPS,-np.inf))
        hi=np.searchsorted(keys,np.nextafter(p+EPS,np.inf),side="right")
        for j,l,r in zip(targets,lo,hi):
            if r-l<2:
                continue
            other=ordered[l:r]
            other=other[(other!=j)&(~etf[other]|(other>j))]
            if len(other):
                hits=(np.abs(x[i+1:i+3,other]-x[i+1:i+3,j,None])<=EPS).all(axis=0)
                possible.update((j,k) for k in other[hits])
    for a,b in sorted(possible):
        common=valid[:,a]&valid[:,b]
        delta=np.abs(x[:,a]-x[:,b])
        match=common&(delta<=EPS)
        n=int(match.sum())
        if n<60 or min(len(np.unique(x[match,j])) for j in (a,b))<20:
            continue
        yield a,b,int(common.sum()),n,int((common&(delta==0)).sum())


def run(base,root):
    checked(base/"calendar-v1",CALENDAR)
    checked(base/"inputs-v4",INPUTS)
    checked(base/"dated-v1",DATED)
    extra=[(base/"chain-v5"/f"part-{i:06d}",p) for i,p in enumerate(inc.ADDITIONAL)]
    previous=None if (base/"incremental-v3").exists() else inc.shipped(base)+extra
    days=rotation_dates.sessions(dict(start_year=2011,end_year=2025))
    signals=[i-1 for i in range(days.index("2011-01-03"),len(days)) if days[i][:7]!=days[i-1][:7]]
    with inc.connect(base,previous) as db:
        db.execute("SET temp_directory = ?",[str(root.parent/"spill")])
        db.read_parquet(str(base/"inputs-v4/prices.parquet")).create_view("etfs")
        db.read_parquet(str(base/"calendar-v1/result.parquet")).create_view("calendar")
        db.register("sessions",pd.DataFrame({"day":pd.to_datetime(days),"ix":range(len(days))}))
        db.execute("""CREATE TEMP TABLE us AS SELECT id,code,coalesce(asset_class='ETF',false) fund
            FROM instruments WHERE market='US' AND currency='USD'""")
        db.execute("""CREATE TEMP TABLE prices AS SELECT id,ix,close_price AS p FROM daily
            JOIN us USING(id) JOIN sessions ON day=session WHERE NOT fund AND economic IS NOT NULL AND NOT recovered
            UNION ALL SELECT id,ix,close_price FROM etfs JOIN us USING(id)
            JOIN sessions ON day=session WHERE valid AND NOT recovered""")
        names=dict(db.execute("SELECT id,code FROM us").fetchall())
        funds={i for i, in db.execute("SELECT id FROM us WHERE fund").fetchall()}
        require(len(funds)==9044 and len(names)==len(set(names.values())),"Unexpected directory")
        records=[]
        coverage=[]
        for year in range(2011,2026):
            indices=[i for i in signals if days[i+1][:4]==str(year)]
            start=indices[0]-62
            frame=db.execute("SELECT * FROM prices WHERE ix BETWEEN ? AND ?",[start,indices[-1]]).fetchnumpy()
            ids,col=np.unique(frame["id"],return_inverse=True)
            x=np.full((indices[-1]-start+1,len(ids)),np.nan)
            x[frame["ix"]-start,col]=frame["p"]
            require(np.isfinite(x).sum()==len(col),"Invalid or duplicate marks")
            etf=np.isin(ids,list(funds))
            for i in indices:
                window=x[i-start-62:i-start+1]
                usable=np.isfinite(window).sum(axis=0)>=60
                coverage.append((days[i],int(sum(usable&etf)),int(sum(usable&~etf))))
                for a,b,n,near,exact in pairs(window,etf):
                    records.append((days[i],days[i+1],names[ids[a]],names[ids[b]],ids[a],ids[b],
                                    bool(etf[b]),n,near,exact,days[i-62]))
            print(year,len(records),flush=True)
        db.register("matches",pd.DataFrame(records,columns=
            "signal fill code peer id other peer_etf common near_count exact_count window_start".split()))
        db.register("coverage_by_signal",pd.DataFrame(coverage,columns=["signal","etfs","others"]))
        db.execute("""CREATE TEMP TABLE detail AS WITH actions_by_day AS (
            SELECT m.id,m.other,m.signal,t.ex_date,
              max(CASE WHEN t.id=m.id THEN t.kind END) k1,max(CASE WHEN t.id=m.other THEN t.kind END) k2,
              max(CASE WHEN t.id=m.id THEN t.amount END) x1,max(CASE WHEN t.id=m.other THEN t.amount END) x2,
              bool_or(t.events<>1 OR t.wrong_unit) AS uncertain
            FROM matches m JOIN actions t ON t.id IN (m.id,m.other)
             AND t.ex_date BETWEEN m.window_start::DATE AND m.signal::DATE GROUP BY ALL),
          evidence AS (
            SELECT id,other,signal,count(*) AS event_dates,
              countif(NOT uncertain AND k1=k2 AND x1=x2) AS same_terms FROM actions_by_day GROUP BY ALL)
          SELECT m.*,coalesce(event_dates,0) AS action_dates,coalesce(same_terms,0) AS matching_actions,
            a.control_evidence IS NOT NULL AS candidate,b.control_evidence IS NOT NULL AS peer_candidate,
            a.evidence_state AS prior_state,b.evidence_state AS peer_state,false AS splice_allowed
          FROM matches m LEFT JOIN evidence USING(id,other,signal)
          JOIN calendar a ON a.signal=m.signal::DATE AND a.code=m.code
          LEFT JOIN calendar b ON b.signal=m.signal::DATE AND b.code=m.peer""")
        require(db.execute("SELECT count(*) FROM detail").fetchone()[0]==len(records),"Lost matches")
        db.execute("""CREATE TEMP TABLE flags AS SELECT signal,code,peer,candidate,peer_candidate FROM detail
               UNION ALL SELECT signal,peer,code,peer_candidate,candidate FROM detail WHERE peer_etf""")
        export(db,"SELECT * FROM detail ORDER BY signal,code,peer",root/"peers.parquet")
        export(db,"SELECT * FROM coverage_by_signal ORDER BY signal",root/"coverage.csv")
        export(db,"""SELECT code,peer,min(signal) first_signal,max(signal) last_signal,count(*) windows,
            sum(exact_count=63) exact_windows,sum(action_dates) action_window_dates,
            sum(matching_actions) matched_window_dates,sum(candidate AND peer_candidate) competing
            FROM detail GROUP BY code,peer ORDER BY competing DESC,windows DESC,code,peer""",root/"pairs.csv")
        stats=db.execute("""SELECT count(*) windows,count(DISTINCT f.code) funds,
            countif(candidate) eligible,countif(candidate AND peer_candidate) competing,
            countif(candidate AND peer_candidate AND evidence_state<>'quote_overlap') additional
            FROM (SELECT signal,code,bool_or(candidate) candidate,bool_or(peer_candidate) peer_candidate
                  FROM flags GROUP BY ALL) f JOIN calendar c ON f.signal::DATE=c.signal AND f.code=c.code""").fetchdf().iloc[0].to_dict()
        report=dict(parent=CALENDAR,dated=DATED,inputs=INPUTS,tail=inc.ADDITIONAL[-1],signals=len(signals),
          addresses=len(names),pairs=len({(r[2],r[3]) for r in records}),stats=stats,certified=False,
          files={p.name:snap.sha(p) for p in root.iterdir()})
        print(report)
        (root/"summary.json").write_bytes(json_bytes(report))


if __name__=="__main__":
    base,out=map(Path,sys.argv[1:])
    publish(out,lambda root:run(base,root))
