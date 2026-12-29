"""Research-only matched experiments over the EODHD ETF grid."""
from pathlib import Path
import sys

import duckdb
import numpy as np
import pandas as pd

from quantlab.identity_priority import VERIFIED, STUDY
from quantlab.qualification_policy import BENCHMARKS
from quantlab.qualified_replay import checked, require, publish
from quantlab.universe_returns import export


def load_peers(base,days,ranked):
    checked(base/"peer-check-v2",VERIFIED)
    peers={days[i-1]:set() for i in ranked}
    with duckdb.connect() as db:
        db.read_parquet(str(base/"peer-check-v2/verified.parquet")).create_view("evidence")
        rows=db.execute("""SELECT signal,fill,code,peer,window_start FROM evidence
                           WHERE relative_days>=60""").fetchall()
    require(len(rows)==20314,"Incomplete peer evidence")
    calendar={days[i-1]:(days[i],days[i-63]) for i in ranked}
    for day,fill,a,b,start in rows:
        require(a!=b and calendar.get(day)==(fill,start),"Misdated peer")
        peers[day].add(tuple(sorted((a,b))))
    require(sum(map(len,peers.values()))==len(rows),"Duplicated peer")
    return peers


def variants(base,days,codes,data,flags,ranked,root,*,drivers=False):
    from quantlab.quality_tiers import classify
    peers=load_peers(base,days,ranked)
    tiers=classify(days,codes,data,flags,ranked,peers,root)
    if drivers:
        # Diagnostic only. Cross two factors, screening TVIX and screening other tickers.
        j=codes.index("TVIX")
        only,others={},{}
        for i,ids in ranked.items():
            allowed=set(tiers["reconciled"][i])
            only[i]=ids if j in allowed else ids[ids!=j]
            others[i]=np.array([k for k in ids if k==j or k in allowed],dtype=int)
        return peers,(("tvix",only),("others",others))
    isolated={}
    for i,ids in tiers["reconciled"].items():
        excluded={s for pair in peers[days[i-1]] for s in pair}
        isolated[i]=np.array([j for j in ids if codes[j] not in excluded],dtype=int)
        require(set(tiers["strict"][i])<=set(isolated[i]) and set(ids)<=set(ranked[i]),
                "Non-nested quality tiers")
    return peers,(("expanded",ranked),("reconciled",tiers["reconciled"]),
                  ("isolated",isolated),("strict",tiers["strict"]))


def audit_targets(root,label,portfolios,days,codes,peers):
    records=[]
    for name,path in portfolios.items():
        if name in BENCHMARKS:
            continue
        for i,target in path.items():
            signal=days[i-1]
            names={codes[j] for j in target}
            require(abs(sum(v[0] for v in target.values())-1)<1e-10,"Incomplete funding")
            conflicts=[(a,b) for a,b in peers[signal] if a in names and b in names]
            require(label=="control" or not conflicts,"Peer conflict after refill")
            records.extend((name,signal,days[i],codes[j],v[0]) for j,v in target.items())
    with duckdb.connect() as db:
        db.register("targets",pd.DataFrame(records,columns=["scenario","signal","planned","code","weight"]))
        export(db,"SELECT * FROM targets ORDER BY scenario,signal,code",root/(label+".parquet"))


if __name__=="__main__":
    from quantlab.canonical_backtest import run
    drivers=sys.argv[1:2]==["--drivers"]
    base,study,out=map(Path,sys.argv[2 if drivers else 1:])
    require(study.name==STUDY,"Different frozen study")
    publish(out,lambda root:run(base,study.resolve(),root,tiered=True,drivers=drivers))
