"""P49.2 Omit each scored reset once, retaining all later decisions."""
from bisect import bisect_left
from datetime import date

import numpy as np

from quantlab import history_accounts, lag_audit, lag_execution, mix_audit
from quantlab.general_gaps import FULL
from quantlab.historian import require


def evaluate(panel, orders, selected, lag, account):
    """Return fractional growth and peak loss keyed by the omitted decision date.

    Scenario zero retains the P48 schedule. Other scenarios differ at one
    execution only. At that close the old holdings carry forward with no fee.
    """
    require(panel.keys() in (lag_execution.BONDS, lag_execution.GLOBAL), "Invalid P49 basket")
    lag_audit.verify(panel, orders, selected, lag, account)
    days = history_accounts.sessions()
    start = bisect_left(days, "2011-01-01")
    elapsed = (date.fromisoformat(days[-1]) - date.fromisoformat(days[start-1])).days
    omissions = sorted(d for d in selected if d >= days[start])
    skip = {d: j for j, d in enumerate(omissions, 1)}
    fills = {i + lag if i else 0: day for i, day in enumerate(days) if day in selected}
    symbols = sorted(panel)
    prices = np.array([[float(r["total_index"]) for r in panel[s]] for s in symbols]).T
    holdings = np.zeros((len(omissions) + 1, len(symbols)))
    values = np.empty((len(days), len(holdings)))
    for i, price in enumerate(prices):
        if i:
            holdings *= price / prices[i-1]
        if i in fills:
            day = fills[i]
            target = np.array([float(orders[day][k]) for k in symbols])
            gross = holdings.sum(axis=1) if i else np.full(len(holdings), 10000.)
            # Solve post-cost wealth by contraction. The fee function has
            # Lipschitz constant 0.0005 because target weights sum to one.
            net = gross
            for _ in range(6):
                traded = np.abs(net[:, None] * target - holdings).sum(axis=1)
                net = gross - 0.0005 * traded
            reset = net[:, None] * target
            require(np.allclose(net + 0.0005 * np.abs(reset - holdings).sum(axis=1),
                                gross, rtol=1e-13, atol=0), "P49 costs did not reconcile")
            if day in skip:
                reset[skip[day]] = holdings[skip[day]]
            holdings = reset
        values[i] = holdings.sum(axis=1)

    path = values[start-1:]
    require(np.isfinite(path).all() and (path > 0).all(), "Invalid P49 wealth")
    growth = (path[-1] / path[0]) ** (365.25 / elapsed) - 1
    loss = 1 - (path / np.maximum.accumulate(path, axis=0)).min(axis=0)
    baseline = account["periods"][FULL]
    mix_audit.check(baseline["cagr"], growth[0])
    mix_audit.check(baseline["max_drawdown"], loss[0])
    return {day: dict(cagr=str(float(growth[j])), max_drawdown=str(float(loss[j])))
            for day, j in skip.items()}
