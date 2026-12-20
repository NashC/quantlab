"""P50 independent interval accounting with constant units between trades."""
from datetime import date

import numpy as np

from quantlab import history_accounts
from quantlab.historian import require


def verify(panel, orders, scenarios, lag, paths):
    days = history_accounts.sessions()
    first = next(i for i,d in enumerate(days) if d >= "2011") - 1
    elapsed = (date.fromisoformat(days[-1]) - date.fromisoformat(days[first])).days
    names = sorted(panel)
    levels = np.array([[float(r["total_index"]) for r in panel[s]] for s in names]).T
    monthly = {}
    for i,d in enumerate(days):
        monthly.setdefault(d[:7], []).append(i)
    indices = {days[v[0]]:v[lag if v[0] else 0] for v in monthly.values()}
    targets = {d: np.array([float(w[s]) for s in names]) for d,w in orders.items()}
    require(scenarios.keys() == paths.keys(), "Incomplete missed reset audit")
    for missed, decisions in scenarios.items():
        require(days[0] in decisions and missed not in decisions, "Invalid missed reset audit schedule")
        dates = sorted(decisions)
        stops = [indices[d] for d in dates[1:]] + [len(days)]
        units = np.zeros(len(names))
        values = np.empty(len(days))
        for d,stop in zip(dates, stops, strict=True):
            start = indices[d]
            held = units * levels[start]
            gross = held.sum() if start else 10000.
            target = targets[d]
            net = gross
            for _ in range(6):
                net = gross - .0005 * np.abs(target*net-held).sum()
            units = target*net / levels[start]
            values[start:stop] = (levels[start:stop]*units).sum(axis=1)
        path = values[first:]
        growth = (path[-1]/path[0])**(365.25/elapsed)-1
        loss = 1 - (path/np.maximum.accumulate(path)).min()
        require(abs(growth-float(paths[missed]["cagr"])) < 1e-11 and
                abs(loss-float(paths[missed]["max_drawdown"])) < 1e-11,
                "Missed reset interval audit mismatch")
