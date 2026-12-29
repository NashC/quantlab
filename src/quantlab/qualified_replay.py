"""Matched validation of recovered prices and isolated corporate action sensitivities."""
from collections import Counter
import csv
import ctypes
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import duckdb
import numpy as np

from quantlab import corrected_grid as grid, correction_ledger as ledger, economic_replay as replay
from quantlab import gld_review as study, world_database, world_quality
from quantlab.action_triage import RECOVERY
from quantlab.codec import json_bytes
from quantlab.historian import require
from quantlab.normalization_review import CONFIG, dates, frozen, publish, snap

BOOK="a9d19349e0f70e88e0429f8990a0ed1f8b221b753a39a4a470de7e9d0dc90e82"
ACTIONS="8de57d5ebd9cdb5c911deb843ada0bb6927433364ad4803ca61482892816bc61"
PRIOR="93d65c6c90c3d72f8e9f454a6866488c7a3faeccb70c8fb95c785adc5a39f039"
c=study.c


def checked(folder,pin):
    require(snap.sha(folder/"summary.json")==pin,"Unexpected package")
    doc=json.loads((folder/"summary.json").read_bytes())
    require(all(snap.sha(folder/k)==v for k,v in doc["files"].items()),"Package changed")
    return doc


def inputs(base,folder,ref):
    saved=c.archive_matrix._get(c.DEFAULT_ROOT/"archive-runs",c.study.RECEIPTS[2011])
    packet,_=c.archive_matrix._load(c.DEFAULT_ROOT/"archive-matrices",saved["plan"]["matrix"])
    days=packet["days"]
    meta,cat=c.archive_catalog._read(folder,ref["catalog"])
    original=meta["checkpoint"]
    codes=[r["code"] for r in cat]
    require(original==ref["checkpoint"] and packet["source"]==dict(checkpoint=original,pin=None)
            and codes==sorted(set(codes)),"Study mismatch")
    checked(base/"recovery-v1",RECOVERY)
    recovered=base/"recovery-v1/prices.parquet"
    with TemporaryDirectory() as tmp:
        path=Path(tmp)/"copy.duckdb"
        src=dates.DEFAULT_DATABASE
        with duckdb.connect(str(src),read_only=True,config=CONFIG):
            require(not Path(str(src)+".wal").exists() and
                    ctypes.CDLL(None).clonefile(os.fsencode(src),os.fsencode(path),0)==0,"Need clean APFS clone")
        with duckdb.connect(str(path),read_only=True,config=CONFIG) as db:
            # The live projection can be ahead of the last quality review. Bind the reviewed
            # prefix and reject every appended US ETF or US directory change.
            world_database.check_schema(db)
            vintage,schema,screen,n,_,checks=db.execute("SELECT * FROM checkpoint").fetchone()
            prefix=frozen(db,base/"archive-splits-next")
            require(n>=prefix>original["responses"] and checks==world_database.table_checks(db),
                    "Projection drift")
            study.same_etf_inputs(db,original,dict(vintage=vintage,schema=schema,screen_version=screen,responses=n))
            print("Verified receipt lineage and table checks",n,flush=True)
            data=c.roll.extract(db,days,codes,liquidity=True)
            db.execute("CREATE TEMP TABLE overlay AS SELECT * FROM read_parquet(?)",[str(recovered)])
            names=[r[0] for r in db.execute("""SELECT DISTINCT code FROM overlay WHERE market='US'
                   AND code IN (SELECT unnest(?)) ORDER BY code""",[codes]).fetchall()]
            require(names==["GCE","ICDXF","MJX","WPAY"],"Unexpected overlay names")
            db.execute("""CREATE TEMP TABLE combined AS
                SELECT id,ordinal,session,open_price,high,low,close_price,adjusted_close::DOUBLE AS adjusted_close,volume
                FROM prices WHERE id IN (SELECT DISTINCT id FROM overlay)
                UNION ALL SELECT id,ordinal,session,open_price,high,low,close_price,adjusted_close::DOUBLE,volume
                FROM overlay""")
            require(not db.execute("SELECT 1 FROM combined GROUP BY id,session HAVING count(*)>1 LIMIT 1").fetchall(),
                    "Ambiguous overlay")
            db.execute("CREATE TEMP VIEW prices AS SELECT * FROM combined")
            revised=c.roll.extract(db,days,names,liquidity=True)
    directory=dict(zip(codes,cat))
    events={e.code:e for e in c.register() if c.linkage(e,directory)=="matched"}
    counts=Counter(r["isin"] for r in cat if r["identities"]==1)
    mask=np.array([c.archive_qualification._blocked(dict(r,observed=len(days)),counts,days) is None for r in cat])
    cols=[codes.index(name) for name in names]
    require(not mask[cols].any(),"Recovered name passed identity gate")
    return days,codes,data,cat,mask,events,cols,revised


def overlay(data,cols,revised):
    old=data["observed"][:,cols]
    require(np.all(revised["observed"][old]),"Lost observed prices")
    gains=(revised["observed"] & ~old).sum(axis=0)
    for field,values in revised.items():
        require(data[field][:,cols].shape==values.shape,"Wrong panel shape")
        data[field][:,cols]=values
    return gains.tolist()


def arms(book):
    known=[r for r in book if r["scope"]=="documented"]
    provisional=[r for r in book if r["scope"]=="hypothetical"]
    require(len(provisional)==4 and known,"Wrong ledger")
    yield "original",[]
    yield "recovered",[]
    yield "documented",known
    for r in provisional:
        yield r["code"]+"_"+r["session"],known+[r]
    yield "joint",book


def run(base,folder,root):
    key=folder.name
    snap.verify(folder,key)
    ref=json.loads((folder/"replay.json").read_bytes())
    actions=checked(base/"action-review-v2",ACTIONS)
    require(actions["reach"]["study"]==key,"Wrong study")
    book=ledger.read(base/"versioned",BOOK,2,key)
    prior=checked(base/"corrected-grid",PRIOR)
    require(prior["snapshot"]==key and prior["ledger"]==BOOK,"Prior grid mismatch")
    with (base/"corrected-grid/runs.csv").open() as f:
        prior_runs={(int(r["version"]),int(r["start"]),r["scenario"]):r for r in csv.DictReader(f)
                    if r["duplicate_bp"]=="0"}
    days,codes,data,cat,mask,events,cols,revised=inputs(base,folder,ref)
    paths=[(int(y),n,v) for y,group in ref["results"].items() for n,v in group.items()]
    require(len(paths)==84,"Expected 84 controls")
    outputs,monthly,orders,results,summary=[],[],{},{},{}
    for arm,patch in arms(book):
        if arm=="recovered":
            gains=dict(zip([codes[j] for j in cols],overlay(data,cols,revised)))
        cells=[(k,days.index(r["session"])-1,codes.index(r["code"])) for r in patch
               for k in ("ret","discount","vendor","event")]
        before=[data[k][i,j].tobytes() for k,i,j in cells]
        with ledger.checkout(data,days,codes,patch,hypotheses=True):
            portfolios=study.grid(days,codes,data,cat,mask,events)
            if arm=="original":
                original=portfolios
            if arm=="documented":
                documented=portfolios
            comparator="original" if arm in ("original","recovered","documented") else "documented"
            baseline=original if comparator=="original" else documented
            diffs={n:{days[i]:entry for i,t in schedule.items()
                      if (entry:=replay.difference(baseline[n][i],t,codes))}
                   for n,schedule in portfolios.items()}
            orders[arm]=diffs
            batch=[]
            for year,n,control in paths:
                metrics,returns=grid.stats(days,codes,data,portfolios[n],events,year,
                                            control if arm=="original" else None)
                results[arm,year,n]=metrics
                base_metrics=results[comparator,year,n]
                if arm in ("original","recovered","documented","joint"):
                    version={"original":0,"recovered":0,"documented":1,"joint":2}[arm]
                    check=prior_runs[version,year,n]
                    require(all(abs(v-float(check[k]))<1e-9 for k,v in metrics.items()),"Prior result drift")
                num=sum(int(d[:4])>=year for d in diffs[n])
                if arm=="recovered" or (comparator=="documented" and year>=2016):
                    require(metrics==base_metrics and num==0,"Unexpected effect")
                row=dict(arm=arm,comparator=comparator,start=year,scenario=n,changed_months=num,**metrics,
                         **{"delta_"+k:v-base_metrics[k] for k,v in metrics.items()})
                row["delta_cagr_bp"]=10000*row["delta_cagr"]
                batch.append(row)
                monthly.extend(dict(arm=arm,start=year,scenario=n,period=i+1,growth=float(v))
                               for i,v in enumerate(returns))
            outputs.extend(batch)
            summary[arm]=dict(**grid.describe(batch),comparator=comparator,
                              changed_months=sum(map(len,diffs.values())))
            print(arm,summary[arm],flush=True)
        require(before==[data[k][i,j].tobytes() for k,i,j in cells],"Rollback failed")
    require(len(outputs)==672,"Incomplete grid")
    replay.write_csv(root/"runs.csv",outputs)
    replay.write_csv(root/"monthly.csv",monthly)
    (root/"orders.json").write_bytes(json_bytes(orders))
    snap.verify(folder,key)
    report=dict(snapshot=key,ledger=BOOK,actions=ACTIONS,recovery=RECOVERY,prior_grid=PRIOR,
                added_observations=gains,controls=84,arms=summary,rollbacks_verified=True,
                certified=False,files={p.name:snap.sha(p) for p in root.iterdir()})
    (root/"summary.json").write_bytes(json_bytes(report))


if __name__=="__main__":
    base,folder,out=map(Path,sys.argv[1:])
    publish(out,lambda root:run(base,folder.resolve(),root))
