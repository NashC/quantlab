"""Compare idle cash and a tradable BIL reserve on a fixed ETF schedule."""
from datetime import date

import numpy as np

from quantlab import archive_strategy
from quantlab.archive_rules import _returns
from quantlab.historian import require


def _target(weights):
    require(isinstance(weights, np.ndarray) and not np.ma.isMaskedArray(weights)
            and weights.ndim == 1 and weights.size and weights.dtype.kind in "fiu"
            and np.isfinite(weights).all() and (weights >= 0).all()
            and (weights <= 1).all(), "Invalid ETF weights")
    target = np.array(weights, dtype=np.float64, copy=True)
    total = float(target.sum())
    require(total <= 1 + 1e-12, "ETF targets exceed available capital")
    if total > 1:
        target /= total
    return target


def _index(index, size):
    return (type(index) is int or isinstance(index, np.integer)) and 0 <= index < size


def invest(weights, index):
    """Combine idle cash and existing BIL into one target before trading."""
    target = _target(weights)
    require(_index(index, len(target)), "Invalid BIL column")
    target[index] += max(0., 1. - float(target.sum()))
    return target


def simulate(days, returns, schedule, fee_bp, reserve=None):
    """Mark the previous holdings before each closing trade, with no final sale.

    Day zero is the opening fill. Return row i runs from close i to close i+1.
    A reserve index points to BIL in both the return matrix and the targets.
    """
    require(isinstance(days, (list, tuple)) and len(days) >= 2
            and all(type(day) is str and date.fromisoformat(day).isoformat() == day for day in days)
            and all(a < b for a, b in zip(days, days[1:])), "Expected ordered ETF sessions")
    returns = _returns(returns, len(days)-1)
    require(type(schedule) is dict and 0 in schedule and all(_index(i, len(days)) for i in schedule),
            "Expected a day-zero fill and in-range execution dates")
    require(type(fee_bp) is int and 0 <= fee_bp <= 100, "Invalid ETF fees")
    assets = np.zeros(returns.shape[1])
    cash = 10000.
    cost = turnover = 0.
    wealth = np.empty(len(days))
    for i in range(len(days)):
        if i:
            assets *= 1 + returns[i-1]
        if i in schedule:
            raw = schedule[i]
            target = _target(raw) if reserve is None else invest(raw, reserve)
            require(target.shape == assets.shape, "ETF target and return columns differ")
            assets, cash, _, fee, traded = archive_strategy._fill(assets, cash, target, fee_bp/10000)
            cost += fee
            turnover += traded
        wealth[i] = float(assets.sum()) + cash
    require(np.isfinite(wealth).all() and wealth.min() > 0, "Invalid ETF account path")
    peaks = np.maximum(10000., np.maximum.accumulate(wealth))
    elapsed = (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days
    result = dict(ending_wealth=float(wealth[-1]), cagr=float((wealth[-1]/10000)**(365.25/elapsed)-1),
                  max_drawdown=float((1-wealth/peaks).max()), cost=cost, turnover=turnover)
    require(all(np.isfinite(x) for x in result.values()), "Invalid ETF reserve metrics")
    return dict(wealth=wealth.tolist(), **result)
