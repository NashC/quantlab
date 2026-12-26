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


# Pinned native closes verified by gold_etf_quote_check against both CSV hashes.
NATIVE = {"TNA": ("2013-12-11","66.94","66.13"), "RXL": ("2011-09-20","55.58","52.77")}


def verify_native(code, prior_day, prior, close):
    """Preserve the contiguous archive path. Resolve RXL only on its observed grid."""
    day, first, last = NATIVE[code]
    require(prior_day == day)
    if code == "RXL":
        # A half-step tie also admits the adjacent grid point. Pin the observed side.
        require((prior,close) == (55.580799999999996,52.7696))
    for archived, native in zip((prior,close),(first,last)):
        value = Decimal(str(archived))
        if code == "TNA":
            require(value == Decimal(native))
        else:
            # The reconstructed four-decimal price is on a 16 x $0.0001 grid.
            grid = Decimal(".0016")
            nearest = (value/grid).to_integral_value()*grid
            require(abs(value-nearest) <= Decimal("1e-12"))
            require(abs(nearest-Decimal(native)) <= grid/2)
    return float(first),float(last)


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
        else:
            verify_native(code,q["days"][j-1],event["prior"],event["close"])
        approved.add((key,day))
        value=(event["close"]+float(event["reference"]))/event["prior"]-1
        marks[day]=dict(code=code,key=key,day=day,value=value,quarter=i,offset=j,
                        scope="Qualified holding",basis="cent reconciled" if code=="RXL" else "exact")
    require(len(approved)==5 and len(marks)==5)
    touched=index.update((data["snapshot"],data["batch"]),approved)
    qualified=index.ready-base
    cases=[]
    alternate=[]
    rx=marks["2011-09-21"]
    _,before,after=NATIVE["RXL"]
    cash=Decimal(REFERENCES["RXL",rx["day"]][0])
    alternative=dict(rx,value=float((Decimal(after)+cash)/Decimal(before)-1),
                     scope="Price sensitivity only",basis="independent cents")
    for (rule,first,last),cells in sorted(index.missing.items()):
        if (rule,first,last) not in qualified:
            continue
        fixes=[marks[day] for key,day in sorted(cells,key=lambda cell:cell[1]) if day in marks and key==marks[day]["key"]]
        require(len(fixes)==len(cells))
        qs=data["quarters"][first:last+1]
        a=account(qs,rule,fixes)
        b=account(qs,rule,fixes,data["funds"]["SPY"])
        require(a["uses"]+b["uses"]==len(fixes))
        case=dict(rule=rule,first=first,last=last,day=fixes[0]["day"],
                  dates=[m["day"] for m in fixes],strategy=a,control=b)
        cases.append(case)
        if rx in fixes:
            revised=[alternative if m is rx else m for m in fixes]
            alt=account(qs,rule,revised)
            require(alt["uses"]==a["uses"])
            alternate.append(dict(case,strategy=alt))
    require(len(base)==359 and len(qualified)==len(cases)==227 and len(alternate)==54)
    require({(c["rule"],c["first"],c["last"]) for c in cases} == qualified)
    remaining=index.remaining()
    names={data["funds"]["SPY"]:"SPY"}
    for q in data["quarters"]:
        for picks in q["picks"].values():
            for key,code in picks[:10]:
                require(names.setdefault(key,code)==code)
    for row in remaining["rows"]:
        row["cells"]=[[names[key],day] for key,day in row["cells"]]
    return dict(remaining=remaining,marks=marks,cases=cases,affected=touched,strict=len(base),
                sensitivity=dict(marks={rx["day"]:alternative,"2013-12-12":marks["2013-12-12"]},
                                 cases=alternate),
                combined=sum(len(index.missing[w])>1 for w in qualified))
