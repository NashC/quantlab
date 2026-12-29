"""Reconcile the US ETF priority list against the same vintage. Never modify prices."""
from collections import Counter
import csv
from datetime import date
import json
from math import isclose
from pathlib import Path
import sys

import duckdb

from quantlab import coverage_review, rotation_dates
from quantlab.normalization_review import CONFIG, PIN, dates, frozen, h, json_bytes, publish, snap


def decision(row,events,bars):
    factor=float(row["share_factor"])
    if events:
        if len(events)!=1:
            return "multiple_actions"
        ex,terms=events[0]
        a,b=map(float,terms.split("/"))
        if not isclose(a/b,factor):
            return "terms_conflict"
        if row["status"]=="adjusted_supports_factor" and ex in bars and abs(bars[ex])<.3:
            return "already_adjusted_date_mismatch"
        return "action_review"
    day=date.fromisoformat(row["session"])
    if any(d!=day and abs(r)>.35 and abs((1+r)/factor-1)<.1 for d,r in bars.items()):
        return "opposing_move_review"
    return "unconfirmed_scale"


PEERS={"EPV":("VGK","EZU"),"SVXY":("UVXY","VIXY"),"ZSL":("SLV","AGQ")}


def context(db,n,row):
    # Diagnostic only. Co-movement does not establish an action or its effective date.
    peers=PEERS[row["code"]]
    rows=db.execute("""SELECT code,session,open_price::DOUBLE,close_price::DOUBLE,sha256
        FROM prices JOIN receipts USING(id) WHERE market='US' AND id<=? AND code IN (?,?)
        AND session BETWEEN (CAST(? AS DATE)-10) AND CAST(? AS DATE) ORDER BY code,session""",
        [n,*peers,row["session"],row["session"]]).fetchall()
    out=[]
    for peer in peers:
        data=[r for r in rows if r[0]==peer][-3:]
        (_,_,_,before,_),(_,prev,_,prior,_),(_,day,op,cl,sha)=data
        h.require(str(day)==row["session"] and str(prev)==row["prior_session"],"Wrong peer session")
        out.append(dict(code=peer,prior_return=prior/before-1,opening_gap=op/prior-1,
                        raw_return=cl/prior-1,sha256=sha))
    return out


def run(source,study,root):
    snap.verify(study,study.name)
    days=rotation_dates.sessions(dict(start_year=2011,end_year=2025))
    names,active,_=coverage_review.demand(study,days)
    indices={d:i for i,d in enumerate(days)}
    counts=Counter()
    hits=[]
    peers={}
    with duckdb.connect(str(dates.DEFAULT_DATABASE),read_only=True,config=CONFIG) as db:
        db.begin()
        n=frozen(db,source)
        h.require(snap.sha(source/"priority.csv")==json.loads((source/"summary.json").read_bytes())
                  ["files"]["priority.csv"],"Changed priorities")
        with (source/"priority.csv").open() as f:
            rows=[r for r in csv.DictReader(f) if r["focus"]=="true"]
        h.require(len(rows)==len({(r["id"],r["session"]) for r in rows})==76,"Unexpected population")
        actions=db.execute("""SELECT code,ex_date,terms,sha256 FROM splits JOIN receipts USING(id)
            WHERE market='US' AND id<=? AND code IN (SELECT unnest(?))""",[n,[r["code"] for r in rows]]).fetchall()
        nearby=db.execute("""SELECT id,session,close_price::DOUBLE FROM prices
            WHERE id IN (SELECT unnest(?)) ORDER BY id,session""",[[int(r["id"]) for r in rows]]).fetchall()
        for r in rows:
            code=r["code"]
            day=date.fromisoformat(r["session"])
            events=[(d,t) for c,d,t,sha in actions if c==code and abs((d-day).days)<=7 and sha==r["split_sha256"]]
            prices=[(d,p) for i,d,p in nearby if i==int(r["id"]) and abs((d-day).days)<=16]
            bars={d:p/q-1 for (_,q),(d,p) in zip(prices,prices[1:]) if q and p and abs((d-day).days)<=14}
            h.require(isclose(bars[day],float(r["observed_return"]),abs_tol=1e-7),"Price mismatch")
            reason=decision(r,events,bars)
            counts[reason]+=1
            overlap=indices.get(r["session"]) in active.get(code,set())
            if overlap:
                peers[code]=context(db,n,r)
                hits.append((code,r["session"],reason))
            r.update(disposition=reason,selected=code in names,in_selected_window=overlap,
                     terms="|".join(f"{d} {t}" for d,t in events),
                     surrounding_moves="|".join(f"{d} {v:.6f}" for d,v in bars.items() if abs(v)>.3),
                     applied=False)
    with (root/"dispositions.csv").open("x",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    result=dict(parent=PIN,study=study.name,counts=counts,selected_windows=hits,peers=peers,applied=0,certified=False,
                files={"dispositions.csv":snap.sha(root/"dispositions.csv")})
    (root/"summary.json").write_bytes(json_bytes(result))
    print(result)


if __name__=="__main__":
    source,study,out=map(Path,sys.argv[1:])
    publish(out,lambda stage:run(source,study.resolve(),stage))
