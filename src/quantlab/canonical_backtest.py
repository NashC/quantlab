"""Canonical ETF replay. Retrospective identity controls are not dated membership."""
from quantlab import volume_basis
from collections import Counter
import csv
import json
from pathlib import Path
import sys

import duckdb
import numpy as np

from quantlab.canonical_history import PANEL
from quantlab.qualification_policy import BENCHMARKS
from quantlab.qualified_replay import (BOOK,PRIOR,c,checked,grid,json_bytes,ledger,publish,
                                       replay,require,snap)
from quantlab.universe_returns import export

INPUTS="c9b2c4c146b112fba384798e97537360a9bb3729a63ed713e28380d068221b1d"
CAUSES="4b5cd3a6c96e407df6523331febe56178ea28d78040a0c22d213341373d8d05d"
IDENTITY="c70e7ee9ccf31e9087bf65f753f1b826b147cf719afeb5d79c435cfa7741d14e"


def attach(db,base):
    folder=base/"inputs-v4"
    require(checked(folder,INPUTS)["parent"]==PANEL,"Wrong engine")
    for name in ("universe","prices"):
        db.read_parquet(str(folder/(name+".parquet"))).create_view(name)


def matrix(db,days,codes):
    shape=(len(days),len(codes))
    data={k:np.full(shape if k in ("close","adj") else (len(days)-1,len(codes)),np.nan)
          for k in ("close","adj","dollars","ret","discount","vendor")}
    data["event"]=np.zeros_like(data["ret"],bool)
    data["observed"]=np.zeros(shape,bool)
    flags=np.full(data["ret"].shape,255,np.uint8)
    volume_basis.register(db)
    reader=db.execute("""WITH symbols AS (SELECT unnest(?) AS code,generate_subscripts(?,1)-1 AS j),
                dates AS (SELECT unnest(?::DATE[]) AS session,generate_subscripts(?,1)-1 AS i)
        SELECT i,j,close_price AS p,adjusted_close AS a,volume/divisor as traded_shares,valid,economic,vendor,action,status,
            cash,recovered FROM prices JOIN symbols USING(code) JOIN dates USING(session)
            LEFT JOIN split_intervals z ON z.id=prices.id AND session>=z.since::date AND session<z.until_day::date""",
        [codes,codes,days,days])
    while True:
        part=reader.fetch_df_chunk(64)
        if part.empty:
            break
        require(not part.loc[part.valid,"traded_shares"].isna().any(),"Missing split basis")
        ij=part.i.to_numpy(),part.j.to_numpy()
        require(not part.duplicated(["i","j"]).any() and not data["observed"][ij].any(),"Duplicate observation")
        data["observed"][ij]=True
        data["close"][ij]=part.p.where(part.valid)
        data["adj"][ij]=part.a.where(part.valid)
        t=part[part.i>0]
        k=t.i.to_numpy()-1,t.j.to_numpy()
        data["dollars"][k]=(t.p*t.traded_shares).where(t.valid)
        data["ret"][k]=t.economic
        data["vendor"][k]=t.vendor
        data["event"][k]=(t.action!=0)|t.status.isin([4,5,6,7])
        flags[k]=np.where(t.recovered,254,t.status)
        data["discount"][k]=t.economic
    rows=db.execute("""SELECT code,session::VARCHAR,cash FROM prices WHERE cash IS NOT NULL
                    AND session>? AND session<=?""",[days[0],days[-1]]).fetchall()
    index={d:i for i,d in enumerate(days)}
    pos={s:j for j,s in enumerate(codes)}
    for code,day,cash in rows:
        if day in index and code in pos:
            i,j=index[day]-1,pos[code]
            prior=data["close"][i,j]
            data["discount"][i,j]=(data["close"][i+1,j]/(prior-cash)-1
                if prior>cash and np.isfinite(data["ret"][i,j]) else np.nan)
    return data,flags


def load_panel(base,folder):
    snap.verify(folder,folder.name)
    checked(base/"causes-v1",CAUSES)
    checked(base/"identity-v2",IDENTITY)
    checked(base/"corrected-grid",PRIOR)
    ref=json.loads((folder/"replay.json").read_bytes())
    days=c.archive_matrix.rotation_dates.sessions(dict(start_year=2011,end_year=2025))
    _,cat=c.archive_catalog._read(folder,ref["catalog"])
    codes=[r["code"] for r in cat]
    directory=dict(zip(codes,cat))
    with duckdb.connect(config={"threads":2,"memory_limit":"1GB"}) as db:
        attach(db,base)
        rows=db.execute("SELECT code,isin,identity_status FROM universe ORDER BY code").fetchall()
        require([(r["code"],r["isin"]) for r in cat]==[r[:2] for r in rows],"Different directory")
        master=np.array([r[2]!="quarantine" for r in rows])
        data,flags=matrix(db,days,codes)
    print("Loaded canonical returns",flush=True)
    events={e.code:e for e in c.register() if c.linkage(e,directory)=="matched"}
    counts=Counter(r["isin"] for r in cat if r["identities"]==1)
    mask=np.array([c.archive_qualification._blocked(dict(r,observed=len(days)),counts,days) is None for r in cat])
    with (base/"corrected-grid/runs.csv").open() as f:
        prior={(int(r["duplicate_bp"]),int(r["start"]),r["scenario"]):r for r in csv.DictReader(f)
               if r["version"]=="1"}
    book=ledger.read(base/"versioned",BOOK,1,folder.name)
    return ref,days,cat,codes,data,flags,master,events,mask,prior,book


def run(base,folder,root,*,dated=False,tiered=False,drivers=False):
    require(not drivers or tiered,"Driver comparison requires tiers")
    require(not (dated and tiered),"Choose one sensitivity grid")
    ref,days,cat,codes,data,flags,master,events,mask,prior,book=load_panel(base,folder)
    summaries,records,monthly,calendar,changes={ },[],[],[],{}
    blocked=[]
    with ledger.checkout(data,days,codes,book):
        ranked=c.study.rank_panel(days,codes,data,mask,events)
        require(len(ranked)==180,"Signal mismatch")
        available={}
        for i,ids in ranked.items():
            # Exclude unexplained, extreme, recovered and missing dates. Accept matched
            # dividend conventions only after the existing full-window comparison passes.
            allowed=master[ids]&np.isin(flags[i-253:i-1][:,ids],[9,10]).all(axis=0)
            available[i]=ids[allowed]
            calendar.append(dict(signal=days[i-1],fill=days[i],original=len(ids),
                master=int(master[ids].sum()),qualified=int(allowed.sum())))
        if tiered:
            from quantlab import tier_replay
            peers,variants=tier_replay.variants(base,days,codes,data,flags,ranked,root,drivers=drivers)
            calendar=[dict(signal=days[i-1],fill=days[i],original=len(ids),
                           **{label:len(r[i]) for label,r in variants}) for i,ids in ranked.items()]
        elif dated:
            from quantlab.dated_identity import screen
            variants = screen(base,root,days,codes,data,ranked)
        else:
            variants = (("identity",{i:v[master[v]] for i,v in ranked.items()}),("canonical",available))
        controls={}
        screens=(3,) if tiered else (0,3)
        for label,ranks in (("control",ranked),*variants):
            byvol={v:c.study.select(days,codes,data,ranks,events,2011,v,"reset") for v in c.FLOORS}
            for bp in screens:
                arm=label+"_"+str(bp)
                kwargs={"peers":peers} if tiered and label!="control" else {}
                portfolios,audit=c.portfolios(days,cat,data,byvol,duplicate_bp=bp or None,**kwargs)
                if tiered:
                    tier_replay.audit_targets(root,label,portfolios,days,codes,peers)
                if label=="control":
                    controls[bp]=portfolios
                diffs={n:{days[i]:v for i,t in path.items()
                           if (v:=replay.difference(controls[bp][n][i],t,codes))}
                       for n,path in portfolios.items()}
                changes[arm]=dict(orders=diffs,audit=audit)
                batch=[]
                for y,group in ref["results"].items():
                    year=int(y)
                    for name in group:
                        if name not in BENCHMARKS:
                            require(all(set(t)<=set(ranks[i]) for i,t in portfolios[name].items()),"Invalid order")
                        try:
                            metrics,growth=grid.stats(days,codes,data,portfolios[name],events,year,None)
                        except ValueError as exc:
                            if label=="control" or name in BENCHMARKS or not str(exc).startswith("Unpriced existing holding on "):
                                raise
                            i=days.index(str(exc).split()[-1])
                            previous=max(d for d in portfolios[name] if d<i)
                            missing=[codes[j] for j in portfolios[name][previous]
                                     if not np.isfinite(data["close"][i:i+3,j]).all()]
                            blocked.append(dict(arm=arm,start=year,scenario=name,reason=str(exc),
                                                missing_prior_targets=sorted(missing)))
                            continue
                        old=prior[bp,year,name]
                        if label=="control" or name in BENCHMARKS:
                            require(all(np.isclose(v,float(old[k]),atol=1e-9,rtol=1e-11) for k,v in metrics.items()),
                                    f"Control drift {arm} {year} {name} {metrics} {old}")
                        require(np.isclose(10000*np.prod(1+growth),metrics["wealth"],rtol=1e-12),"Wealth mismatch")
                        row=dict(arm=arm,start=year,scenario=name,changed_months=sum(d[:4]>=y for d in diffs[name]),
                                 **metrics,**{"delta_"+k:v-float(old[k]) for k,v in metrics.items()})
                        row["delta_cagr_bp"]=row["delta_cagr"]*10000
                        batch.append(row)
                        monthly.extend(dict(arm=arm,start=year,scenario=name,period=j+1,growth=float(v))
                                       for j,v in enumerate(growth))
                records.extend(batch)
                active=[r for r in batch if r["scenario"] not in BENCHMARKS]
                summaries[arm]=dict(**grid.describe(active),median_bp=float(np.median(
                    [r["delta_cagr_bp"] for r in active])),gaps=sum(r["gaps"] for r in active))
                print(arm,summaries[arm],flush=True)
    require(len(records)+len(blocked)==84*len(screens)*(1+len(variants)),"Incomplete replay")
    (root/"blocked.json").write_bytes(json_bytes(blocked))
    for name,values in (("runs",records),("monthly",monthly),("eligibility",calendar)):
        replay.write_csv(root/(name+".csv"),values)
    (root/"orders.json").write_bytes(json_bytes(changes))
    report=dict(inputs=INPUTS,identity=IDENTITY,causes=CAUSES,ledger=BOOK,snapshot=folder.name,prior=PRIOR,
                certified=False,blocked=len(blocked),results=summaries,files={p.name:snap.sha(p) for p in root.iterdir()})
    if tiered:
        report.update(peer_evidence=tier_replay.VERIFIED,retrospective_population=True)
    if dated:
        from quantlab.canonical_panel import MASTER
        report.update(master=MASTER, retrospective_population=True)
    (root/"summary.json").write_bytes(json_bytes(report))


if __name__=="__main__":
    dated=sys.argv[1:2]==["--dated"]
    base,study,out=map(Path,sys.argv[2 if dated else 1:])
    publish(out,lambda root:run(base,study.resolve(),root,dated=dated))
