"""Reconcile Swiss boundary distributions and investigate zero-volume repricing. Offline only."""
from collections import Counter
from decimal import Decimal
from pathlib import Path
import json
from math import isfinite
import sys
import duckdb

from quantlab.gold_lab import checked
from quantlab.gold_silver import PARENT
from quantlab.market_intervals import COVERAGE,investigate
from quantlab.world_blockers import GRID
from quantlab.historian import require

GLOBAL="4ae751711f3e0c16d6fc5125b58b1bacec11cc846d56e77e1890c7fd96d5e158"


def distribution_factor(first,last,cash):
    """Match both the adjusted basis and the gross cash return."""
    p,q,u,v,c=(Decimal(str(x)) for x in (first[0],last[0],first[1],last[1],cash))
    require(all(x.is_finite() and x>0 for x in (p,q,u,v)) and c.is_finite() and 0<=c<p,
            "Invalid cash or prices")
    gross=(q+c)/p
    require(abs(v/u-q/(p-c))<=Decimal("0.0001") and Decimal(".8")<gross<Decimal("1.2"),
            "Unreconciled adjusted move")
    return float(gross)


def swiss(db,records):
    ids={k for row in records for leg in row["legs"] for why,k,i in leg if why=="absent"}
    actions={}
    for k,day,n,kind,amount,wrong,receipt in db.sql(
            "select id,ex_date::date,events,kind,amount,wrong_unit,receipt from a").fetchall():
        if k in ids:
            actions.setdefault(k,[]).append((str(day),n,kind,amount,wrong,receipt))
    proof={}
    def resolve(key,a,b,reason,*,bars,tape,days):
        if reason!="action" or b-a!=2 or a<1 or a+1 in bars:
            return reason,None
        hits=[x for x in actions.get(key,()) if days[a]<=x[0]<=days[b+1]]
        if len(hits)!=1:
            return reason,None
        day,n,kind,cash,wrong,receipt=hits[0]
        if n!=1 or kind!="cash" or not cash or cash<=0 or wrong is not False or not receipt:
            return reason,None
        if day not in (days[a],days[b],days[b+1]):
            return reason,None
        indices=[a,b,b+1]
        if days[a]==day:
            indices.insert(0,a-1)
        if any(i not in bars or not all(x is not None and isfinite(x) and x>0
                   for x in (bars[i][0],bars[i][1],bars[i][3]))
                   or bars[i][4] is not False or bars[i][5] is not False for i in indices):
            return reason,None
        if bars[b][2]!=3 or any(i not in tape or tape[i][0]!=bars[i][0] for i in indices if i!=b):
            return reason,None
        for i,j in zip(indices,indices[1:]):
            factor=distribution_factor(bars[i],bars[j],cash if day==days[j] else 0)
            if j!=b:
                require(abs(factor-1-tape[j][1])<1e-10,"Strict cash anchor disagrees")
            else:
                multiple=factor
        proof[key,a,b]=dict(day=day,receipt=receipt,amount=cash,inside=day==days[b],
                           id=key,start=days[a],stop=days[b],factor=multiple)
        return "missing",multiple
    return resolve,proof


def changed(db,days,market):
    causes=Counter()
    rows={}
    for item in market["blocked"]:
        for failure in item["failures"]:
            if failure["reason"]!="changed zero-volume mark":
                continue
            k=failure["id"]
            a,b=days.index(failure["first"])-1,days.index(failure["last"])
            if (k,a,b) in rows:
                continue
            bars=db.execute("""select i,px,adj,volume from b where id=? and i between ? and ? order by i""",
                            [k,a,b+1]).fetchall()
            require([x[0] for x in bars]==list(range(a,b+2)),"Incomplete volume sequence")
            require(all(isfinite(px) and isfinite(adj) and isfinite(vol)
                        and px>0 and adj>0 and vol>=0 for _,px,adj,vol in bars),
                    "Invalid volume evidence")
            prior=bars[0]
            jumps=[]
            for current in bars[1:]:
                if current[3]==0:
                    if current[1:3]!=prior[1:3]:
                        jumps.append((current[0],current[1]/prior[1]-1,current[2]/prior[2]-1))
                else:
                    prior=current
            require(jumps,"No changed zero-volume mark")
            cause=("basis discrepancy" if any(abs(x-y)>1e-4 for _,x,y in jumps) else
                   "extreme move" if any(abs(x)>=.2 for _,x,y in jumps) else "untraded repricing")
            causes[cause]+=1
            rows[k,a,b]=dict(id=k,start=days[a],stop=days[b],reason=cause,changes=len(jumps))
    return dict(distinct=len(rows),causes=causes,intervals=list(rows.values()))


def run(root,wide,history,out):
    from quantlab.gold_lab import fingerprint
    from quantlab.gold_endpoint_accounts import ACTIONS
    from hashlib import sha256
    checked(root/"execution.json",PARENT)
    meta=json.loads((root/"execution.json").read_bytes())
    checked(root/"gold.parquet",meta["signals"])
    checked(wide/"world74.json",GRID)
    checked(wide/"coverage77.json",COVERAGE)
    checked(wide/"global83.json",GLOBAL)
    grid=json.loads((wide/"world74.json").read_bytes())
    coverage=json.loads((wide/"coverage77.json").read_bytes())
    baseline=json.loads((wide/"global83.json").read_bytes())
    volume={}
    with duckdb.connect() as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        folders={m:history/f"breadth-v{v}"/m for m,v in db.sql(
            "select distinct market,vintage from gold where market!='US'").fetchall()}
        hashes={m:fingerprint(f/"all_actions.parquet") for m,f in folders.items()}
        require(sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()==ACTIONS,"Actions changed")
        hashes={str(f.relative_to(history)):fingerprint(f) for m,folder in folders.items()
                if m!="TO" for f in folder.glob("bars-*.parquet")}
        require(sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()==
                "ec516d3ae9d5736b3be9b4bf77ff28339242f69c1aee6125a0de23beddd5d261","Bars changed")
        for m in ("LSE","XETRA","KO"):
            db.read_parquet(str(folders[m]/"bars-*.parquet"),union_by_name=True).create_view("b",replace=True)
            volume[m]=changed(db,meta["markets"][m]["days"],baseline["markets"][m])
            print(m,volume[m]["causes"])
        db.read_parquet(str(folders["SW"]/"all_actions.parquet")).create_view("a")
        records=coverage["markets"]["SW"]["records"]
        resolve,proof=swiss(db,records)
        result=investigate(root,wide,folders["SW"],meta["markets"]["SW"],"SW",grid["rows"],
                           records,resolver=resolve)
    previous={x["index"]:x for x in baseline["markets"]["SW"]["results"]}
    extra=[]
    for x in result["results"]:
        if x["index"] in previous:
            require(previous[x["index"]]==x,"Changed prior account")
        else:
            extra.append(x)
    require(len(previous)==38 and len(extra)==16 and len(proof)==3 and
            len({x["index"] for x in extra})==len(extra),"Unexpected cash recovery scope")
    require({(e["id"],e["start"],e["stop"]) for e in proof.values()} <=
            {(k,a,b) for x in extra for k,a,b,_,_ in x["intervals"]},"Unbound cash receipt")
    print("Swiss extra",len(extra),"receipts",len(proof))
    with out.open("x") as stream:
        json.dump(dict(source=GLOBAL,volume=volume,swiss=extra,cash=list(proof.values()),
                       mode="cash sensitivity",promotions=0),stream,sort_keys=True,allow_nan=False)


if __name__=="__main__":
    run(*map(Path,sys.argv[1:]))
