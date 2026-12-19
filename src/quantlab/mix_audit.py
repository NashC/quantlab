"""Independent P38 verification from total indices and component target averages."""

from datetime import date
from math import isclose

import numpy as np

from quantlab.historian import require

RULES = ("equal","relative_126","absolute","volatility")


def check(value, expected):
    require(isclose(float(value),float(expected),rel_tol=1e-9,abs_tol=1e-10), "Independent mix mismatch")


def risk(paths, data):
    series = np.array([paths[k] for k in RULES],dtype=float)
    cov = np.cov(series)
    vol = np.sqrt(np.diag(cov)*252)
    actual = np.std(paths["mix"],ddof=1)*np.sqrt(252)
    check(data["volatility"]["mix"],actual)
    if actual:
        check(data["ratio"],vol.mean()/actual)
    for i,k in enumerate(RULES):
        check(data["volatility"][k], vol[i])
        if cov.sum()>0:
            check(data["risk_shares"][k],cov[i].sum()/cov.sum())
        for j,n in enumerate(RULES):
            if vol[i]*vol[j]:
                check(data["correlation"][k][n],cov[i,j]*252/(vol[i]*vol[j]))


def reconstruct(levels,targets,rate,lag):
    holdings = np.zeros(levels.shape[1])
    marks,fees,turn,bills = [],[],[],[]
    for i,prices in enumerate(levels):
        if i:
            holdings *= prices/levels[i-1]
        gross = holdings.sum() if i else 10000.
        traded = 0.
        signal = i-lag if i else 0
        if signal in targets and (not i or signal>0):
            weights = targets[signal]
            lo,hi = 0.,gross
            for _ in range(52):
                net = (lo+hi)/2
                traded = abs(weights*net-holdings).sum()
                if net + rate*traded > gross:
                    hi = net
                else:
                    lo = net
            holdings = weights*net
        marks.append(holdings.sum())
        bills.append(holdings[0]/marks[-1])
        fees.append(rate*traded)
        turn.append(traded/gross)
    return tuple(map(np.array,(marks,fees,turn,bills)))


def verify(panel,inputs,schedules,accounts,diversification):
    names = ["BIL",*sorted(set(panel)-{"BIL"})]
    days = [r["date"] for r in panel["BIL"]]
    levels = np.array([[float(r["total_index"]) for r in panel[k]] for k in names]).T
    start = next(i for i,d in enumerate(days) if d >= "2011")
    paths = {}
    for name,orders in schedules.items():
        selected = [name] if name in RULES else [k for k in RULES if name != "omit_"+k]
        targets = {}
        for i,d in enumerate(days):
            if i and d[:7]==days[i-1][:7]:
                continue
            votes = [inputs[g]["targets"][k][d] for g in ("countries","real_assets") for k in selected]
            target = np.mean([[float(w.get(s,0)) for s in names] for w in votes],axis=0)
            require(np.max(abs(target-[float(orders[d][s]) for s in names]))<1e-14,"Changed pooled target")
            targets[i] = target
        paths[name] = verify_cases(days, levels, targets, accounts[name], start)
    risk(paths,diversification)


def verify_cases(days, levels, targets, cases, start):
    for case,rate,lag in (("monthly",.0005,0),("cost15",.0015,0),("delay",.0005,1)):
        marks,fees,turn,bills = reconstruct(levels,targets,rate,lag)
        a = cases[case]
        check(a["cost_usd"],fees[start:].sum())
        check(a["mean_bil"],bills[start:].mean())
        if case=="monthly":
            returns = marks[start:]/marks[start-1:-1]-1
        for window,row in a["periods"].items():
            first,last = window.split("–")
            left = sum(d[:4]<first for d in days)
            right = sum(d[:4]<=last for d in days)
            path = marks[left-1:right]
            elapsed = (date.fromisoformat(days[right-1])-date.fromisoformat(days[left-1])).days
            check(row["turnover"],turn[left:right].sum())
            check(row["cagr"],(path[-1]/path[0])**(365.25/elapsed)-1)
            check(row["max_drawdown"],1-min(path/np.maximum.accumulate(path)))
            check(row["total_return"],path[-1]/path[0]-1)
    return returns
