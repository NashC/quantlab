"""Recheck only affected discovery intervals from exact ex-date components."""
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path
from fractions import Fraction
import json,math
import numpy as np


def load(path):
    receipts=defaultdict(dict)
    for line in Path(path).read_text().splitlines():
        market,key,unit,events=json.loads(line)
        if key in receipts[market]:
            raise ValueError("Duplicate listing receipt")
        grouped=defaultdict(list)
        for e in events:
            if e is None:
                grouped=None
                break
            if e[0]>"2020-12-31":
                raise ValueError("Outside discovery")
            grouped[e[0]].append(e[1:])
        receipts[market][key]=(unit,grouped,sorted(grouped or {}))
    return receipts


def terms(rows,unit):
    cash=Fraction(0)
    split=None
    for kind,value,ccy in rows:
        if kind=='div' and unit and ccy==unit and not isinstance(value,bool):
            v=Fraction(str(value))
            if v<=0:
                raise ValueError
            cash+=v
        elif kind=='splits' and split is None:
            a,b=map(Fraction,value.split('/'))
            if a<=0 or b<=0 or a==b:
                raise ValueError
            split=a/b
        else:
            raise ValueError
    return float(cash),float(split or 1)


def repair(b,days,receipts,counts):
    ids,i,p,a,vol,recovered,status,r=[b[k].to_numpy() for k in
        ('id','i','px','adj','volume','recovered','status','ret')]
    fresh=r.astype(float,copy=True)
    promote=np.zeros(len(b),bool)
    good=(vol>0)&(p>0)&(a>0)&np.isfinite(p+a+vol)&~recovered
    if 'unmatched' in b:
        good &= ~b.unmatched.to_numpy(bool)
    valid=good & np.roll(good,1) & (ids==np.roll(ids,1)) & (i==np.roll(i,1)+1)
    valid[0]=False
    for j in np.flatnonzero(valid & np.isin(status,[4,5,13])):
        unit,grouped,dates=receipts[ids[j]]
        prev,day=days[i[j]-1],days[i[j]]
        if grouped is None:
            continue
        k=bisect_right(dates,prev)
        if k<len(dates) and dates[k]<day:
            continue
        rows=grouped.get(day,[])
        if status[j]==5 and len(rows)<2:
            continue
        try:
            cash,split=terms(rows,unit)
        except (ValueError,ZeroDivisionError,TypeError,OverflowError,AttributeError):
            continue
        gross=split*(p[j]+cash)/p[j-1]
        vendor=a[j]/a[j-1]
        basis=p[j-1]/split
        if not (math.isfinite(gross) and math.isfinite(vendor) and gross>0):
            continue
        if abs(gross-vendor)>.0001 and not (0<cash<basis and abs(p[j]/(basis-cash)-vendor)<=.0001):
            continue
        if status[j]==13 and (not math.isfinite(r[j]) or abs(gross-1-r[j])>1e-12):
            continue
        fresh[j]=gross-1
        promote[j]=True
        counts[int(status[j])]+=1
    b["ret"]=fresh
    return promote
