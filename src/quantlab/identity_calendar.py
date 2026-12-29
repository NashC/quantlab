"""Calendar of available listing evidence without projecting a later directory backward."""
from pathlib import Path
import sys

import duckdb
import numpy as np
import pandas as pd

from quantlab.canonical_backtest import INPUTS, attach, checked, require, publish, json_bytes, snap
from quantlab.canonical_panel import MASTER
from quantlab.dated_identity import evidence
from quantlab.universe_returns import export

DATED="89e67f2441868e6e0b818a896b8936553b7c198ad674176787e55264040a32e8"

CALENDAR="""
WITH panel AS (
 SELECT code,signal,fill,
 CASE WHEN cast(observed_at AS DATE)<signal THEN listing_id END AS observed_listing,
 CASE WHEN cast(observed_at AS DATE)<signal AND identity_status<>'quarantine'
      THEN security_id END AS observed_security
 FROM universe CROSS JOIN dates
), notices AS (
 SELECT p.code,p.signal,count(*) AS records,
        bool_or((p.code=e.old_code AND e.effective<=p.fill) OR
                (p.code=e.new_code AND e.effective>p.fill)) AS blocked,
        max(e.publication) AS latest_notice
 FROM panel p JOIN edges e ON p.code IN (e.old_code,e.new_code)
 WHERE e.publication<=p.signal AND e.effective IS NOT NULL
 GROUP BY p.code,p.signal
)
SELECT p.*,n.latest_notice,n.records,a.decision AS control_evidence,
 CASE WHEN n.blocked THEN 'dated_exclusion'
      WHEN a.decision='quote_overlap' THEN 'quote_overlap'
      WHEN observed_security IS NOT NULL THEN 'directory_observed'
      WHEN n.records>0 THEN 'transition_evidence_only'
      ELSE 'unverified' END AS evidence_state,
 false AS research_authorized
 FROM panel p LEFT JOIN notices n USING(code,signal) LEFT JOIN candidates a USING(code,signal)
"""


def validate_paths(folder):
    months=pd.read_csv(folder/"monthly.csv")
    keys=["arm","start","scenario"]
    runs=pd.read_csv(folder/"runs.csv").set_index(keys,verify_integrity=True).sort_index()
    returns=months.set_index(keys+["period"],verify_integrity=True).growth.sort_index()
    wealth=(1+returns).groupby(level=[0,1,2]).prod()*10000
    require(len(wealth)==504 and len(returns)==60480 and wealth.index.equals(runs.index)
            and np.allclose(wealth,runs.wealth,rtol=1e-12,atol=0),"Unreconciled paths")
    for bp,prior in [("0","v1_legacy"),("3","v1_screen")]:
        ref=pd.read_csv(folder.parent/"corrected-grid/monthly.csv")
        old=ref[ref.arm==prior].set_index(keys[1:]+["period"],verify_integrity=True).growth.sort_index()
        for arm in ["control_","dated_"]:
            current=returns.loc[arm+bp]
            require(current.index.equals(old.index) and np.allclose(current,old,atol=1e-12,rtol=0),
                    "Monthly reference changed")


def build(base,root):
    folder=base/"dated-v1"
    report=checked(folder,DATED)
    checked(base/"corrected-grid",report["prior"])
    validate_paths(folder)
    edges=pd.DataFrame(evidence(base),columns="old_code new_code publication effective source".split())
    with duckdb.connect(config={"threads":2,"memory_limit":"1GB"}) as db:
        attach(db,base)
        db.register("raw_edges",edges)
        db.execute("""CREATE TEMP TABLE edges AS SELECT old_code,new_code,publication::DATE AS publication,
                    effective::DATE AS effective,source FROM raw_edges""")
        db.read_csv(str(folder/"eligibility.csv")).create_view("dates")
        db.read_parquet(str(folder/"signals.parquet")).create_view("raw_candidates")
        db.execute("CREATE TEMP VIEW candidates AS SELECT code,signal::DATE AS signal,decision FROM raw_candidates")
        db.execute("CREATE TEMP TABLE result AS "+CALENDAR)
        require(db.execute("""SELECT count(*)=9045*180 AND count(DISTINCT (code,signal))=9045*180
            AND count(observed_security)=0 AND countif(latest_notice>signal)=0
            AND count(control_evidence)=227323 FROM result""").fetchone()[0],"Unexpected vintage")
        for table in ("result","edges"):
            export(db,"SELECT * FROM "+table+" ORDER BY 1,2",root/(table+".parquet"))
        counts=dict(db.execute("SELECT evidence_state,count(*) FROM result GROUP BY 1").fetchall())
        print(counts)
        report=dict(parent=DATED,master=MASTER,inputs=INPUTS,counts=counts,certified=False,
                    paths=504,monthly=60480,files={p.name:snap.sha(p) for p in root.iterdir()})
        (root/"summary.json").write_bytes(json_bytes(report))


if __name__=="__main__":
    base,out=map(Path,sys.argv[1:])
    publish(out,lambda root:build(base,root))
