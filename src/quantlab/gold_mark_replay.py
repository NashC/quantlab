"""Scoped historical holding corrections for the fixed ten-position SPY comparison."""
from datetime import date
from math import fsum

from quantlab.gold_price_review import EVIDENCE, compare
from quantlab.gold_quarter_lab import BATCH, PARENT, require

EXPECTED = {("ECYT","2014-05-02"): 12, ("SPY","2015-12-18"): 1, ("SPY","2018-12-21"): 12}


def qualify(data, row):
    """Only a missing interior holding return can be supplied. No orders or exits."""
    code, day, key = row["code"], row["day"], row["key"]
    require((code, day) in EXPECTED and data["snapshot"] == PARENT and data["batch"] == BATCH)
    listing, pair, distribution, _ = EVIDENCE[code,day]
    require(key == listing and pair and row["volume"] > 0)
    check = compare(row, pair, distribution)
    require(check["closes_match"] and check["fits"] and check["cash_check"] in ("Exact","Rounded"))
    require(row["status"] == (10 if code == "SPY" else 13))
    require(bool(row["receipt"]) == (code == "SPY"))
    if code == "SPY":
        require(data["funds"]["SPY"] == key and row["receipt"][0] == 22493)
    matches = [(i,q) for i,q in enumerate(data["quarters"]) if day in q["days"]]
    require(len(matches) == 1)
    index, q = matches[0]
    j = q["days"].index(day)
    require(0 < j < len(q["days"])-1 and q["days"][j-1] == row["prior_day"])
    require(q["tape"][key][j] is None)
    return dict(code=code, key=key, day=day, quarter=index, offset=j,
                value=check["reference_return"], scope="interior holding only")


def account(quarters, rule, mark, spy=None):
    """Independent dollar holdings, with costs solved by bisection."""
    allowed = mark if isinstance(mark,list) else [mark]
    values = {}
    fees = turnover = 0.
    peak, loss = 1., 0.
    path = []
    uses = 0
    for i,q in enumerate(quarters):
        for j,day in enumerate(q["days"]):
            if values:
                for key in values:
                    move = q["tape"][key][j] if j else quarters[i-1]["tape"][key][-1]
                    if move is None:
                        supplied = [x["value"] for x in allowed if x.get("key")==key and x.get("day")==day]
                        require(len(supplied)==1 and j>0)
                        move=supplied[0]
                        uses += 1
                    values[key] *= 1 + move
            if j == 0 and (not i or spy is None):
                keys = [spy] if spy is not None else [k for k,_ in q["picks"][rule][:10]]
                require(len(set(keys)) == (1 if spy is not None else 10))
                require(all(q["tape"][k][0] is not None for k in keys))
                before = fsum(values.values()) if i else 1.
                lo, hi = 0., before
                for _ in range(55):
                    net = (lo+hi)/2
                    traded = fsum(abs(values.get(k,0) - (net/len(keys) if k in keys else 0))
                                  for k in set(keys).union(values))
                    if net + traded*0.0005 > before:
                        hi = net
                    else:
                        lo = net
                values = dict.fromkeys(keys, net/len(keys))
                fees += traded*0.0005
                if i:
                    turnover += traded/before
            nav = fsum(values.values())
            peak = max(peak,nav)
            loss = max(loss,1-nav/peak)
            path.append(nav)
    years = (date.fromisoformat(day)-date.fromisoformat(quarters[0]["days"][0])).days/365.25
    return dict(nav=nav, path=path, drawdown=loss, fees=fees, turnover=turnover/(2*years), uses=uses)


def replays(data):
    marks = {}
    for row in data["priceReview"]:
        if (row["code"], row["day"]) in EXPECTED:
            mark = qualify(data,row)
            marks[mark["day"]] = mark
    cases = []
    for group in data["windows"]:
        rule = group["rule"]
        for first,last,day,code,key in group["single"]:
            if (code,day) not in EXPECTED:
                continue
            mark = marks[day]
            require(mark["key"] == key and first <= mark["quarter"] <= last)
            quarters = data["quarters"][first:last+1]
            strategy = account(quarters,rule,mark)
            control = account(quarters,rule,mark,data["funds"]["SPY"])
            require(strategy["uses"] == int(code == "ECYT") and control["uses"] == int(code == "SPY"))
            cases.append(dict(rule=rule,first=first,last=last,day=day,strategy=strategy,control=control))
    for (code,day),count in EXPECTED.items():
        require(sum(c["day"]==day for c in cases)==count)
    return dict(marks=marks,cases=cases)
