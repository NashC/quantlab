"""Held-only ETF research replays with separate diagnostic and qualified results."""
from decimal import Decimal, ROUND_HALF_UP
from math import isfinite
from quantlab.gold_etf_events import REFERENCES
from quantlab.gold_incremental import QualificationIndex
from quantlab.gold_mark_replay import account
from quantlab.gold_quarter_lab import require, PARENT

CLOSES = {"2015-12-18":(204.86,200.02),"2018-12-21":(247.17,240.70),
          "2020-03-20":(240.51,228.80)}
PANEL = "3775b8216dc92ab02850b0c3a762a09bd5071c28b713d85ea4abe573bc247166"


def corrections(data):
    require(data["snapshot"]==PARENT and data["batch"]==PANEL)
    index=QualificationIndex(data)
    base=index.ready.copy()
    marks={}
    approved=set()
    for event in data["review"]["evidence"]:
        code,day,key=event["code"],event["day"],event["key"]
        if code not in ("RXL","TNA","SPY"):
            continue
        require((code,day) in REFERENCES and event["authorized"] is False)
        amount, places, _, url = REFERENCES[code,day]
        require(event["reference"] == amount and event["url"] == url)
        expected = Decimal(amount).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
        require(Decimal(str(event["cash"])) == expected)
        require(all(isfinite(event[k]) and event[k]>0 for k in ("close","prior","cash")))
        require(event["fits"] is True and event["check"]=="Agrees at stated precision")
        require((key,day) in index.interior and day not in marks)
        require(key=={"SPY":22492,"RXL":20878,"TNA":23656}[code])
        i=next(i for i,q in enumerate(data["quarters"]) if day in q["days"])
        q=data["quarters"][i]
        j=q["days"].index(day)
        require(0<j<len(q["days"])-1 and q["tape"][key][j] is None)
        if code=="SPY":
            require(key==data["funds"]["SPY"] and (event["prior"],event["close"])==CLOSES[day])
            approved.add((key,day))
        value=(event["close"]+float(event["reference"]))/event["prior"]-1
        marks[day]=dict(code=code,key=key,day=day,value=value,quarter=i,offset=j,
                        scope="Qualified holding" if code=="SPY" else "Price sensitivity only")
    require(len(approved)==3 and len(marks)==5)
    touched=index.update((data["snapshot"],data["batch"]),approved)
    qualified=index.ready-base
    cases=[]
    for (rule,first,last),cells in sorted(index.missing.items()):
        if not cells or (len(cells)>1 and (rule,first,last) not in qualified):
            continue
        fixes=[marks[day] for key,day in sorted(cells) if day in marks and key==marks[day]["key"]]
        if len(fixes)!=len(cells):
            continue
        qs=data["quarters"][first:last+1]
        a=account(qs,rule,fixes)
        b=account(qs,rule,fixes,data["funds"]["SPY"])
        benchmark=(rule,first,last) in qualified
        require(benchmark==all(x["code"]=="SPY" for x in fixes))
        require((b["uses"] if benchmark else a["uses"])==len(fixes))
        cases.append(dict(rule=rule,first=first,last=last,day=fixes[0]["day"],
                          dates=[m["day"] for m in fixes],strategy=a,control=b))
    require(len(qualified)==80 and len(cases)==206)
    return dict(marks=marks,cases=cases,affected=touched,strict=len(base),
                combined=sum(len(index.missing[w])>1 for w in qualified))
