"""Reprice exported ETF legs using a piecewise linear fee solution without the engine."""
import csv
import json
import sys
from datetime import date
from pathlib import Path

root = Path(sys.argv[1])
page = (root/"Strategy Builder.html").read_text()
data = json.JSONDecoder().raw_decode(page.split("location.hash==='#etf'?",1)[1])[0]
prices = {
    "2011-09-21": (20878,55.5808,52.7696,.11808),
    "2013-12-12": (23656,66.94,66.13,1.187180),
    "2015-12-18": (22492,204.86,200.02,1.21155),
    "2018-12-21": (22492,247.17,240.70,1.435429),
    "2020-03-20": (22492,240.51,228.80,1.405559),
}


def leg(row, spy):
    holdings = {}
    peak, fees, draw, volume, count = 1., 0., 0., 0., 0
    rate = 5/10000
    days = []
    for q in data["quarters"]:
        if not row["start"] <= q["days"][0] <= row["end"]:
            continue
        if not holdings or not spy:
            targets = [22492] if spy else [key for key,_ in q["picks"][row["rule"]][:10]]
            gross = sum(holdings.values()) or 1.
            old = sorted(holdings.get(k,0.) for k in targets)
            exits = sum(v for k,v in holdings.items() if k not in targets)
            n = len(old)
            for buys in range(n+1):
                fixed = exits + sum(old[buys:]) - sum(old[:buys])
                size = (gross-rate*fixed)/(n+rate*(2*buys-n))
                if (not buys or old[buys-1]<=size) and (buys==n or old[buys]>=size):
                    break
            else:
                raise AssertionError("infeasible trade")
            traded = exits + sum(abs(size-v) for v in old)
            fees += rate*traded
            if holdings:
                volume += traded/gross
            holdings = dict.fromkeys(targets,size)
        peak = max(peak,sum(holdings.values()))
        draw = min(draw,sum(holdings.values())/peak-1)
        days.extend(q["days"])
        following = [] if q["days"][-1]==row["end"] else ["boundary"]
        for j,day in enumerate(q["days"][1:]+following,1):
            for k in holdings:
                move = q["tape"][str(k)][j]
                if move is None:
                    key,before,after,cash = prices[day]
                    assert k==key and day in row["session"]
                    move = (after-before+cash)/before
                    count += 1
                holdings[k] *= 1+move
            if day == "boundary":
                continue
            nav = sum(holdings.values())
            peak = max(peak,nav)
            draw = min(draw,nav/peak-1)
    assert len(days)==int(row["sessions"])
    years = (date.fromisoformat(days[-1])-date.fromisoformat(days[0])).days/365.25
    return nav-1, draw, fees*10000, volume/2/years, count


for filename, expected in [("etf-qualified.csv",227),("etf-sensitivities.csv",54)]:
    if filename=="etf-sensitivities.csv":
        prices["2011-09-21"]=(20878,55.58,52.77,.11808)
    with (root/filename).open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows)==expected
    unique={(r["rule"],r["start"],r["end"]):r for r in rows}
    assert len(unique)==expected
    if expected==227:
        paired={key:r for key,r in unique.items() if "RXL" in r["correction"]}
    else:
        assert paired.keys()==unique.keys()
        for key,row in unique.items():
            assert row["spy_net"]==paired[key]["spy_net"]
            assert abs(float(row["strategy_net"])-float(paired[key]["strategy_net"]))*10000<.01804
    for row in rows:
        assert row["scope"]==("qualified_holding" if expected==227 else "sensitivity_only")
        assert row["snapshot"]==data["snapshot"] and row["batch"]==data["batch"]
        assert int(row["positions"])==10 and int(row["bp_per_side"])==5
        for day,ret in zip(row["session"].split(" | "),row["holding_return"].split(" | "),strict=True):
            _,prior,close,cash=prices[day]
            assert abs(float(ret)-(close+cash-prior)/prior)<1e-12
        a,b = leg(row,False),leg(row,True)
        assert a[4]+b[4]==len(row["session"].split(" | "))
        for prefix,out in [("strategy",a),("spy",b)]:
            for metric,value in zip(["net","drawdown","fees_per_10000"],out[:3]):
                assert abs(float(row[prefix+"_"+metric])-value)<1e-8
        assert abs(float(row["gap_pp"])-(a[0]-b[0])*100)<1e-9
        assert abs(float(row["strategy_annual_turnover"])-a[3])<1e-9
    print(filename,len(rows),"matched")
