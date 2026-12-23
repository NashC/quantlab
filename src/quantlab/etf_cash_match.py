"""Counterfactual portfolio with the comparison strategy's cash target at each fill."""
from datetime import date

import numpy as np

from quantlab.archive_strategy import _fill
from quantlab.historian import require


def match(days, returns, schedule, fee_bp):
    """Scale the original fully invested targets, then let holdings drift between closes."""
    require(len(days) >= 2 and all(type(d) is str and date.fromisoformat(d).isoformat() == d for d in days)
            and all(a < b for a, b in zip(days, days[1:])),
            "Expected ascending experiment dates")
    require(isinstance(returns, np.ndarray) and not np.ma.isMaskedArray(returns)
            and returns.ndim == 2 and returns.shape[0] == len(days)-1 and returns.shape[1] > 0
            and returns.dtype.kind in "iuf" and np.isfinite(returns).all() and (returns > -1).all(),
            "Expected one return per interval and ETF")
    require(type(fee_bp) is int and 0 <= fee_bp <= 100, "Invalid fee")
    require(len(schedule) > 0 and schedule[0][0] == 0, "Missing first fill")
    targets = {}
    previous = -1
    for i, weights, fraction in schedule:
        require(type(i) is int and previous < i < len(days), "Invalid fill sequence")
        require(isinstance(weights, np.ndarray) and not np.ma.isMaskedArray(weights)
                and weights.shape == (returns.shape[1],) and weights.dtype.kind in "iuf"
                and np.isfinite(weights).all() and (weights >= 0).all()
                and abs(float(weights.sum())-1.) <= 1e-12, "Expected fully invested weights")
        require(isinstance(fraction, (float, int, np.floating)) and not isinstance(fraction, bool)
                and 0 <= fraction <= 1+1e-12, "Invalid invested fraction")
        targets[i] = weights.astype(float, copy=False)*min(1., fraction)
        previous = i

    assets = np.zeros(returns.shape[1])
    cash = peak = 10000.
    cost = turnover = drawdown = 0.
    for i in range(len(days)):
        if i:
            assets *= 1 + returns[i-1]
        if i in targets:
            assets, cash, _, fee, traded = _fill(assets, cash, targets[i], fee_bp/10000)
            cost += fee
            turnover += traded
        wealth = float(assets.sum())+cash
        require(np.isfinite(wealth) and wealth > 0, "Invalid matched portfolio")
        peak = max(peak, wealth)
        drawdown = max(drawdown, 1-wealth/peak)
    elapsed = (date.fromisoformat(days[-1])-date.fromisoformat(days[0])).days
    return dict(ending_wealth=wealth, cagr=(wealth/10000)**(365.25/elapsed)-1,
                max_drawdown=drawdown, cost=cost, turnover=turnover)
