"""Independent P34 reconstruction using total indices and a bisection fee solver."""

from datetime import date
from math import isclose

import numpy as np

from quantlab.historian import require


def account(levels, targets, rate, delay, elapsed):
    balances = np.zeros(levels.shape[1])
    fees = turnover = worst = 0.
    peak = 10000.
    for i, values in enumerate(levels):
        if i:
            balances *= values / levels[i-1]
        gross = balances.sum() if i else 10000.
        signal = i-delay if i else 0
        if signal in targets and (not i or signal > 0):
            target = targets[signal]
            low, high = 0., gross
            for _ in range(54):
                net = (low+high)/2
                traded = np.abs(target*net-balances).sum()
                if net+rate*traded > gross:
                    high = net
                else:
                    low = net
            fees += rate*traded
            turnover += traded/gross
            balances = target*net
        wealth = balances.sum()
        peak = max(peak, wealth)
        worst = max(worst, 1-wealth/peak)
    return dict(ending_wealth_usd=wealth, cagr=(wealth/10000)**(365.25/elapsed)-1,
                cost_usd=fees, turnover=turnover, max_drawdown=worst)


def verify(panel, schedules, accounts):
    tickers = sorted(panel)
    days = [row["date"] for row in panel["BIL"]]
    elapsed = (date.fromisoformat(days[-1])-date.fromisoformat(days[0])).days
    levels = np.array([[float(row["total_index"]) for row in panel[k]] for k in tickers]).T
    months = {i:d for i,d in enumerate(days) if not i or days[i-1][:7] != d[:7]}
    def weights(name, day):
        return np.array([float(schedules[name][day][k]) for k in tickers])
    for name in accounts:
        targets = {}
        for i,day in months.items():
            target = weights(name, day)
            if name == "blend" or name.startswith("omit_"):
                votes = [weights(f"relative_{n}",day) for n in (105,126,147) if name != f"omit_{n}"]
                require(np.max(np.abs(target-np.mean(votes,axis=0))) < 1e-14, "Wrong blend target")
            targets[i] = target
        for case, rate, lag in (("monthly",.0005,0),("cost15",.0015,0),("delay",.0005,1)):
            expected = account(levels, targets, rate, lag, elapsed)
            for metric, value in expected.items():
                require(isclose(float(accounts[name][case][metric]),value,rel_tol=1e-10,abs_tol=1e-10),
                        f"P34 independent mismatch {name} {case} {metric}")
