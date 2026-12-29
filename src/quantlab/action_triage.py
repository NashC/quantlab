"""Retrospective EODHD evidence for missing actions. No correction is authorized."""
from collections import Counter, defaultdict
import csv
from datetime import date
from fractions import Fraction
import json
from pathlib import Path
from statistics import linear_regression, median
import sys

import duckdb

from quantlab.normalization_review import CONFIG, PIN, dates, frozen, h, json_bytes, publish, snap
from quantlab.split_disposition import PEERS
from quantlab.calendar import xnys
from quantlab import coverage_review, rotation_dates
from quantlab.split_sensitivity import CASES

PRIOR="a21c5b7d0a09a2f12d12ee6e39fef8158dfa59ac7f1f6715195106e09a405e71"
CONTROL=("SVXY","2018-02-06",1/6)


def classify(siblings,peers,adjusted):
    if any(p["stress"] for p in peers):
        return "preserve_stress_move"
    if adjusted:
        return "do_not_double_adjust"
    if siblings and len(peers)>=2 and all(p["supports"] for p in peers):
        return "supported_hypothesis"
    return "unresolved"


def fit(prices,code,peer,day,factor):
    target,other=prices[code],prices[peer]
    common=sorted(d for d in target.keys() & other.keys() if d<=day)
    h.require(common[-1]==day and len(common)>=63,"Insufficient peer history")
    prior=common[-2]
    # Require adjacent observations on both series, not returns across holes.
    calendar=[d.date() for d in xnys(common[-63],day).sessions]
    adjacent=set(zip(calendar,calendar[1:]))
    h.require((prior,day) in adjacent and (common[-3],prior) in adjacent,"Unaligned event")
    def change(series,d,e):
        return series[e][1]/series[d][1]-1
    # Exclude the previous session as well as the event from the regression.
    sample=[(change(other,a,b),change(target,a,b)) for a,b in zip(common[-63:-3],common[-62:-2])
            if (a,b) in adjacent and min(other[a][2],other[b][2],target[a][2],target[b][2])>0]
    h.require(len(sample)>=40,"Sparse peer fit")
    x,y=zip(*sample)
    beta,intercept=linear_regression(x,y)
    raw=change(target,prior,day)
    predicted=intercept+beta*change(other,prior,day)
    corrected=(1+raw)*factor-1
    residual=abs(corrected-predicted)
    baseline=median(abs(b-intercept-beta*a) for a,b in sample)
    gap=other[day][0]/other[prior][1]-1
    previous=change(other,common[-3],prior)
    return dict(peer=peer,n=len(sample),beta=beta,intercept=intercept,
                median_absolute_error=baseline,expected=predicted,raw=raw,what_if=corrected,
                error=residual,prior_move=previous,opening_gap=gap,
                stress=max(abs(previous),abs(gap))>=.2,
                supports=beta<0 and residual<=.025 and abs(raw-predicted)>=.5)


def context(db,n):
    codes=sorted(set(PEERS).union(*PEERS.values()))
    data=defaultdict(dict)
    hashes={}
    for c,k,sha in db.execute("""SELECT code,kind,sha256 FROM receipts WHERE market='US'
            AND id<=? AND code IN (SELECT unnest(?)) AND kind IN ('div','splits','eod')""",
            [n,codes]).fetchall():
        hashes[c,k]=sha
    h.require(len(hashes)==len(codes)*3,"Incomplete feeds")
    for code,day,op,cl,v,adj in db.execute("""SELECT code,session,open_price::DOUBLE,close_price::DOUBLE,
            volume::DOUBLE,adjusted_close::DOUBLE FROM prices JOIN receipts USING(id) WHERE market='US'
            AND id<=? AND code IN (SELECT unnest(?))""",[n,codes]).fetchall():
        h.require(day not in data[code],"Duplicate observation")
        data[code][day]=(op,cl,v,adj)
    results=[]
    for code,session,divisor in (*CASES,CONTROL):
        day=date.fromisoformat(session)
        factor=1/divisor
        events=db.execute("""SELECT DISTINCT r.code,s.terms,r.sha256 FROM splits s
            JOIN receipts r USING(id) JOIN listings l ON r.market=l.market AND r.code=l.code
            WHERE r.id<=? AND l.id<=? AND r.market='US' AND s.ex_date=?
            AND l.name ILIKE 'ProShares %' AND l.asset_class='ETF' ORDER BY r.code""",[n,n,day]).fetchall()
        siblings=[dict(code=c,terms=t,sha256=sha) for c,t,sha in events if c!=code
                  and float(Fraction(t.split('/')[0])/Fraction(t.split('/')[1]))==factor]
        h.require(not db.execute("""SELECT 1 FROM receipts r JOIN (
            SELECT id,ex_date FROM distributions UNION ALL SELECT id,ex_date FROM splits)
            USING(id) WHERE r.market='US' AND r.id<=? AND r.code=? AND abs(ex_date-?)<=7""",
            [n,code,day]).fetchall(),"Nearby action needs review")
        peers=[fit(data,code,p,day,factor) for p in PEERS[code]]
        previous=max(d for d in data[code] if d<day)
        adjusted=data[code][day][3]/data[code][previous][3]-1
        conflict=abs(adjusted-peers[0]["raw"])>.001
        results.append(dict(adjusted_return=adjusted,code=code,session=session,factor=factor,peers=peers,
                            same_brand_terms=siblings,decision=classify(siblings,peers,conflict),
                            hashes={c:{k:hashes[c,k] for k in ("eod","div","splits")}
                                    for c in (code,*PEERS[code])}))
    return results


RECOVERY="a709f98f1590c6168de954ecdd0da9fb380db8b0bc4cc28a14e5b0acc9b6a5fe"


def reach(db,base,study,n):
    folder=base/"recovery-v1"
    h.require(snap.sha(folder/"summary.json")==RECOVERY,"Different recovery package")
    meta=json.loads((folder/"summary.json").read_bytes())
    path=folder/"prices.parquet"
    h.require(snap.sha(path)==meta["files"][path.name],"Changed prices")
    days=rotation_dates.sessions(dict(start_year=2011,end_year=2025))
    names,_,_=coverage_review.demand(study,days)
    rows=db.execute("""SELECT p.market,p.code,l.asset_class,count(*) FROM read_parquet(?) p
        LEFT JOIN listings l ON p.market=l.market AND p.code=l.code AND l.id<=?
        GROUP BY ALL ORDER BY 1,2""",[str(path),n]).fetchall()
    h.require(sum(r[3] for r in rows)==meta["recovered"] and len(rows)==meta["receipts"],
              "Ambiguous listing join")
    counts=Counter()
    for _,_,asset,total in rows:
        counts[asset]+=total
    return dict(recovery=RECOVERY,study=study.name,by_directory_type=counts,
                selected=len(names),overlap=[c for m,c,_,_ in rows if m=="US" and c in names],
                etfs=[(m,c,total) for m,c,a,total in rows if a=="ETF"])


def run(base,study,root):
    folder=base/"split-disposition"
    h.require(snap.sha(folder/"summary.json")==PRIOR,"Different review")
    prior=json.loads((folder/"summary.json").read_bytes())
    h.require(prior["parent"]==PIN and snap.sha(folder/"dispositions.csv")==prior["files"]["dispositions.csv"],
              "Wrong dispositions")
    snap.verify(study,prior["study"])
    with (folder/"dispositions.csv").open() as f:
        rows=list(csv.DictReader(f))
    with duckdb.connect(str(dates.DEFAULT_DATABASE),read_only=True,config=CONFIG) as db:
        db.begin()
        n=frozen(db,base/"archive-splits-next")
        impact=reach(db,base,study,n)
        cases=context(db,n)
        updates={(c["code"],c["session"]):c for c in cases}
        history=defaultdict(list)
        for rid,d,cl in db.execute("""SELECT id,session,close_price::DOUBLE FROM prices
            WHERE id IN (SELECT unnest(?)) ORDER BY id,session""",[[int(r["id"]) for r in rows]]).fetchall():
            history[rid].append((d,cl))
        for r in rows:
            item=updates.get((r["code"],r["session"]))
            bars=history[int(r["id"])]
            day=date.fromisoformat(r["session"])
            i=next(j for j,(d,_) in enumerate(bars) if d==day)
            factor=float(r["share_factor"])
            nearby=[str(bars[j][0]) for j in range(max(1,i-63),min(i+64,len(bars)))
                    if j!=i and bars[j-1][1]>0 and bars[j][1]>0
                    and (bars[j][0]-bars[j-1][0]).days<=7 and abs(bars[j][1]/bars[j-1][1]/factor-1)<.1]
            reason=r["disposition"]
            if item:
                h.require(item["hashes"][r["code"]]["eod"]==r["eod_sha256"]
                          and abs(item["factor"]-factor)<1e-9,"Candidate changed")
                reason=item["decision"]
            elif reason=="unconfirmed_scale" and nearby:
                reason="longer_reversal_review"
            r.update(review=reason,reciprocal_within_63="|".join(nearby),approved=False)
    with (root/"review.csv").open("x",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (root/"peers.json").write_bytes(json_bytes(cases))
    result=dict(reach=impact,parent=PRIOR,checkpoint=PIN,priority=Counter(r["review"] for r in rows),
                case_counts=Counter(c["decision"] for c in cases),certified=False,applied=0,
                files={p.name:snap.sha(p) for p in root.iterdir()})
    (root/"summary.json").write_bytes(json_bytes(result))
    print(result)


if __name__=="__main__":
    base,study,out=map(Path,sys.argv[1:])
    publish(out,lambda root:run(base,study.resolve(),root))
