"""P50.2 Verify adaptive omission decisions against daily simulated holdings."""
from bisect import bisect_left
from datetime import date
from fractions import Fraction as F

import numpy as np

from quantlab import history_accounts, lag_execution, matched_bills
from quantlab.historian import require


def _boundary(panel, orders, previous, filled, prior, day):
    # A full rebalance leaves all sleeves scaled by the same post-fee wealth.
    held = {k: F(orders[previous][k]) * F(rows[prior]["total_index"]) /
            F(rows[filled]["total_index"]) for k, rows in panel.items()}
    total = sum(held.values())
    return sum(max(0, F(w)-held[k]/total) for k, w in orders[day].items()) >= F(1, 5)


def evaluate(panel, orders, scenarios, lag):
    """Each path suppresses one otherwise required decision and then resumes the rule."""
    require(type(lag) is int and lag in lag_execution.LAGS, "Invalid missed reset lag")
    days = history_accounts.sessions()
    months, risky = matched_bills.validate(orders)
    names = ["BIL", *risky]
    require(isinstance(panel, dict) and panel.keys() == set(names)
            and panel.keys() in (lag_execution.BONDS, lag_execution.GLOBAL)
            and all([r["date"] for r in series] == days for series in panel.values()),
            "Invalid missed reset panel")
    first = {d:i for i,d in enumerate(days) if not i or d[:7] != days[i-1][:7]}
    require(list(first) == months, "Changed monthly calendar")
    require(isinstance(scenarios, dict) and scenarios and all(
        day in first and day >= "2011-01-01" and isinstance(schedule, (set, frozenset))
        and days[0] in schedule and day not in schedule and schedule <= first.keys()
        for day,schedule in scenarios.items()), "Invalid missed reset scenarios")
    prices = np.array([[float(r["total_index"]) for r in panel[s]] for s in names]).T
    require(np.isfinite(prices).all() and (prices > 0).all(), "Invalid missed reset prices")
    keys = sorted(scenarios)
    holdings = np.zeros((len(keys),len(names)))
    values = np.empty((len(days),len(keys)))
    last = [None]*len(keys)
    for i, day in enumerate(days):
        if day in first:
            target = np.array([float(orders[day][k]) for k in names])
            execute = np.ones(len(keys), dtype=bool)
            if i:
                # Decide before applying today's return, using prior-close balances.
                weights = holdings / values[i-1, :, None]
                buys = np.maximum(target-weights, 0).sum(axis=1)
                execute = buys >= .2
                for j in np.flatnonzero(abs(buys-.2) < 1e-11):
                    previous, filled = last[j]
                    execute[j] = _boundary(panel, orders, previous, filled, i-1, day)
                if day in scenarios:
                    j = keys.index(day)
                    require(execute[j], "Omitted decision would not trade")
                    execute[j] = False
            require(np.array_equal(execute, [day in scenarios[k] for k in keys]),
                    "Changed adaptive reset decision")
            decision = day
            fill = i+lag if i else 0
            require(fill < len(days) and days[fill][:7] == day[:7], "Invalid fill date")
        if i:
            holdings *= prices[i]/prices[i-1]
        if i == fill and execute.any():
            prior = holdings[execute]
            gross = prior.sum(axis=1) if i else np.full(len(prior),10000.)
            low, high = np.zeros_like(gross), gross
            for _ in range(52):
                net = (low+high)/2
                fees = .0005*np.abs(net[:,None]*target-prior).sum(axis=1)
                above = net+fees > gross
                high = np.where(above, net, high)
                low = np.where(above, low, net)
            holdings[execute] = net[:,None]*target
            for j in np.flatnonzero(execute):
                last[j] = decision, i
        values[i] = holdings.sum(axis=1)

    start = bisect_left(days,"2011-01-01")-1
    elapsed = (date.fromisoformat(days[-1])-date.fromisoformat(days[start])).days
    path = values[start:]
    require(np.isfinite(path).all() and (path > 0).all(), "Invalid missed reset balances")
    growth = np.expm1(np.log(path[-1]/path[0])*(365.25/elapsed))
    loss = np.max(1-path/np.maximum.accumulate(path,axis=0),axis=0)
    return {day:dict(cagr=str(float(growth[j])), max_drawdown=str(float(loss[j])))
            for j,day in enumerate(keys)}
