"""Retrospective B3 holding chains. Preserve entry, boundary and exit requirements."""
import json
from collections import Counter,defaultdict
from math import isfinite,prod
from pathlib import Path
import sys

import duckdb
from quantlab.gold_endpoint_accounts import check_inputs
from quantlab.gold_lab import checked
from quantlab.gold_monthly_coverage import build_paths
from quantlab.gold_reviewed import PARENT
from quantlab.historian import require

DECADE="78cad885feeb1b3b091250a38be5c21a2f82ea966d6e5d30f9ae08e1a0e3702d"


def bridge(left,right,quotes,actions):
    if actions:
        return "action", []
    if not left or not right or not quotes:
        return "missing anchor", []
    px,adj=left
    end,final=right
    if not all(v and isfinite(v) and v>0 for v in [px,adj,end,final,*quotes]):
        return "invalid price", []
    moves=[b/a-1 for a,b in zip([px,*quotes],quotes+[end])]
    if any(abs(x)>=.20-1e-12 for x in moves):
        return "extreme", []
    if abs(prod(1+x for x in moves)/(final/adj)-1)>.0001:
        return "basis", []
    return "reconstructed",moves


def run(root,history,report,out, *, scoped=False):
    checked(report,DECADE)
    checked(root/"execution.json",PARENT)
    meta=json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    scope=meta["markets"]["SA"]
    checked(root/"SA.parquet",scope["sha256"])
    days=scope["days"]
    records=json.loads(report.read_bytes())["years"]
    exceptions={(k,days.index(day)):(why,q) for r in records.values()
                for k,day,why,q,_ in r["exceptions"]}
    with duckdb.connect() as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        db.read_parquet(str(root/"SA.parquet")).create_view("tape")
        if scoped:
            from quantlab.breadth_inventory import verify_sources
            verify_sources(history.parent, history.parent/"breadth84/final.json")
            folder = history/"breadth-v28/SA"
            checked(folder/"all_actions.parquet","16ffb8ec8b35fc6b144cc36a3a0e6f3a26f8bd7de668806dba94dd91cc5bd002")
        else:
            folder=check_inputs(db,history)["SA"]
        build_paths(db,"SA",scope)
        db.read_parquet(str(folder/"bars-*.parquet")).create_view("raw")
        db.read_parquet(str(folder/"all_actions.parquet")).create_view("acts")
        actions=defaultdict(list)
        for key,d in db.sql("select id,ex_date::date from acts").fetchall():
            actions[key].append(str(d) if d else None)
        anchors={(key,i):(px,adj) for key,i,px,adj in db.sql("""
            with unique_raw as (
              select * from raw qualify count(*) over(partition by id,i)=1)
            select id,i,px,adj from unique_raw join tape using(id,i,px)
            where volume>0 qualify count(*) over(partition by id,i)=1""").fetchall()}
        gaps=defaultdict(list)
        for key,k,i,role in db.sql("from gaps order by id,k,i").fetchall():
            gaps[key,k].append((i,role))
        require(db.sql("select count(*)=count(distinct (id,i)) from tape").fetchone()[0],
                "Duplicate strict tape observation")
        rows=db.sql("select id,k,stop,result from paths where currency='BRL' order by id,k").fetchall()
    results=[]
    for key,k,stop,result in rows:
        checks=[]
        for i,role in gaps[key,k]:
            if not checks or i!=checks[-1][-1][0]+1:
                checks.append([])
            checks[-1].append((i,role))
        chains=[]
        for group in checks:
            a,b=group[0][0]-1,group[-1][0]+1
            quotes=[exceptions.get((key,i)) for i,_ in group]
            moves=[]
            if any(role!="holding" for _,role in group):
                reason="protected boundary or exit"
            elif any(not q or q[0]!="strict gap with exchange trade" for q in quotes):
                reason="missing exchange trade"
            elif b>=stop or (key,a) in exceptions or (key,b) in exceptions:
                reason="unconfirmed exchange anchors"
            else:
                action=any(d is None or days[a]<d<=days[b] for d in actions[key])
                reason,moves=bridge(anchors.get((key,a)),anchors.get((key,b)),
                                    [q[1][0] for q in quotes],action)
            chains.append(dict(start=days[a+1],end=days[b-1],reason=reason,moves=moves))
        require(bool(chains)==(result!="complete"),"Path mismatch")
        results.append(dict(id=key,fill=days[k],baseline=result,chains=chains,
                       candidate=bool(chains) and all(c["moves"] for c in chains)))
    summary=dict(paths=len(rows),complete=sum(r["baseline"]=="complete" for r in results),
                 candidates=sum(r["candidate"] for r in results),promotions=0,
                 reasons=dict(Counter(c["reason"] for r in results for c in r["chains"])))
    if scoped:
        from quantlab.gold_silver import BRIDGES
        from hashlib import sha256
        payload = json.dumps(dict(source=DECADE,summary=summary,paths=results),allow_nan=False)
        require(sha256(payload.encode()).hexdigest()==BRIDGES, "Scoped replay differs from frozen paths")
    with out.open("x") as stream:
        json.dump(dict(source=DECADE,summary=summary,paths=results),stream,allow_nan=False)
    print(summary)


if __name__=="__main__":
    scoped = sys.argv[-1] == "--scoped"
    run(*map(Path,sys.argv[1:-1] if scoped else sys.argv[1:]), scoped=scoped)
