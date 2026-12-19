"""Independent covariance, raw growth and prior-day regime checks for P37."""

from fractions import Fraction
import numpy as np

from quantlab.chrono_audit import check
from quantlab.historian import require


def targets(signals, schedules):
    names = sorted(signals)
    cash = names.index("BIL")
    positions = {r["date"]:i for i,r in enumerate(signals["BIL"])}
    levels = np.array([[float(r["total_index"]) for r in signals[s]] for s in names])
    for day, row in schedules["relative_126"].items():
        i = positions[day]
        raw = np.array([float(row[k]) for k in names])
        filtered = raw.copy()
        for j, k in enumerate(names):
            def level(symbol, n):
                return Fraction(signals[symbol][n]["total_index"])
            if j != cash and level(k,i-1)*level("BIL",i-127) <= level("BIL",i-1)*level(k,i-127):
                filtered[j] = 0
        filtered[cash] = 1 - filtered.sum() + filtered[cash]
        gross = levels[:,i-63:i]/levels[:,i-64:i-1]
        covariance = np.cov(gross-gross[cash])*252
        for key,w in (("absolute",filtered),("combined",filtered),("volatility",raw)):
            sigma = np.sqrt(max(0., w @ covariance @ w))
            scale = .10/sigma if key != "absolute" and sigma > .10 else 1.
            expected = w*scale
            expected[cash] += 1-scale
            for symbol,weight in zip(names,expected,strict=True):
                check(schedules[key][day][symbol],weight)


def account(panel, rows, control, result):
    first = next(i for i,r in enumerate(rows) if r["date"] >= "2011")
    initial = float(rows[first-1]["wealth_usd"])
    part = result["attribution"]
    for name, series in panel.items():
        levels = np.array([float(x["total_index"]) for x in series])
        held = np.array([float(r["sleeves"][name]["after_usd"]) for r in rows[first-1:-1]])
        check(part["assets"][name], held @ (levels[first:]/levels[first-1:-1]-1)/initial)
    check(part["costs"], -sum(float(r["traded_usd"]) for r in rows[first:])*.0005/initial)
    net = np.array([float(r["net_return"]) for r in rows])
    base = np.array([float(r["net_return"]) for r in control])
    before = np.array([float(r["wealth_usd"]) for r in rows[first-1:-1]])
    reset = np.array([rows[i]["date"][:7] != rows[i-1]["date"][:7] for i in range(first,len(rows))])
    changes = net[first:]*before/initial
    check(part["reset"], changes[reset].sum())
    check(part["hold"], changes[~reset].sum())
    trend = np.convolve(np.log1p(base), np.ones(126), mode="valid")[first-126:-1]
    gaps = np.log1p(net[first:])-np.log1p(base[first:])
    for key,mask in (("up",trend>=0),("down",trend<0)):
        r = result["regimes"][key]
        require(r["sessions"] == int(mask.sum()), "Regime calendar changed")
        if mask.any():
            check(r["growth_gap"],252*gaps[mask].mean())
        else:
            require(r["growth_gap"] is None, "Unexpected empty regime estimate")
