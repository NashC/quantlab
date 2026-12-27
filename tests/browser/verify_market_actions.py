"""Offline check of market action arithmetic and affected endpoint comparisons."""
from collections import Counter, defaultdict
from decimal import Decimal as D
import json
from pathlib import Path
import sys

events, report = map(Path,sys.argv[1:])
plans = json.loads(report.read_bytes())["comparisons"]
held = defaultdict(set)
for n,r in enumerate(plans):
    accounts=r["scenarios"]["endpoint"]
    if all("nav" in leg for leg in accounts):
        for leg in accounts:
            for q in leg["path"]:
                for k,_,_ in q["holdings"]:
                    held[r["plan"]["market"],k].add((q["start"],q["end"],n))
counts={r["plan"]["market"]:Counter() for r in plans}
impact=defaultdict(set)
checked=0
with events.open() as rows:
    for line in rows:
        m,k,d,receipt,kind,x,unit,n,i,p,a,q,b,label=json.loads(line,parse_float=D,parse_int=D)
        d=d[:10]
        assert "2011-01-01"<=d<="2020-12-31"
        counts[m][kind+" / "+label]+=1
        for start,end,num in held[m,k]:
            if start<d<=end:
                impact[kind+" / "+label].add(num)
        if i is None:
            assert label=="off session"
        elif n!=1:
            assert label=="multiple events"
        elif not x or x<=0:
            assert label=="invalid terms"
        elif kind=="cash" and unit is not False:
            assert label=="unit review"
        elif not all(y and y>0 for y in (p,a,q,b)):
            assert label=="missing or ambiguous prices"
        elif kind=="cash":
            if x>=p:
                assert label=="invalid terms"
                continue
            add=abs(b*p-a*(q+x))*10000<=a*(q+x)
            reinvest=abs(b*(p-x)-a*q)*10000<=a*q
            assert label==("both conventions" if add and reinvest else "reinvestment" if reinvest
                           else "cash added" if add else "basis review")
            checked+=1
        else:
            assert kind=="split"
            ratios={"same price basis":D(1),"ratio reflected":x,"inverse ratio":1/x}
            matches=[t for t,r in ratios.items() if abs(b*p-a*q*r)*1000<=a*q*r]
            assert label==("unexplained" if not matches else matches[0] if len(matches)==1 else "ambiguous")
            checked+=1
assert len(counts)==25 and counts==json.loads(events.with_suffix(".summary.json").read_bytes())["markets"]
print("Arithmetic checks",checked,"Affected completed pairs by overlapping category",
      {k:len(v) for k,v in impact.items()})
