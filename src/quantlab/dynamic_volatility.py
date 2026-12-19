"""P30.2 size SPY from trailing daily volatility at the decision close."""

from decimal import Context, Decimal as D, localcontext
from itertools import pairwise

from quantlab import strategy_audit, strategy_rules
from quantlab.explore_multi import UNIVERSE
from quantlab.historian import require
from quantlab.research_actions import growth
from quantlab.research_engine import _amount, _date


def signal(window, lookback):
    """Target 10% annualized SPY risk. BIL absorbs the residual, including the 20% minimum."""
    require(type(lookback) is int and lookback in (63, 21), "Expected 63 or 21 volatility intervals")
    require(isinstance(window, dict) and window.keys() == UNIVERSE.keys()
            and all(isinstance(rows, list) and len(rows) == lookback + 1
                    and all(isinstance(row, dict) for row in rows) for rows in window.values()),
            "Incomplete volatility window")
    rows = window["SPY"]
    days = [row.get("date") for row in rows]
    require(all(a < b for a, b in pairwise(map(_date, days)))
            and all([r.get("date") for r in series] == days for series in window.values()),
            "Unmatched volatility dates")
    levels = tuple(_amount(r.get("total_index"), computed=True) for r in rows)
    sigma, weight = strategy_rules.signal("volatility", levels, lookback=lookback)

    # A shift in every daily return can preserve volatility. Check each gross
    # return first, then the exact second moment from raw ex-date terms.
    with localcontext(Context(prec=80)):
        prior = _amount(rows[0].get("close"))
        require(prior > 0, "Invalid SPY starting close")
        factors = []
        for row, (a, b) in zip(rows[1:], pairwise(levels), strict=True):
            close, cash, split = (_amount(row.get(k)) for k in ("close", "cash", "split"))
            require(close > 0 and split > 0, "Invalid SPY close or split")
            factor = growth(prior, close, cash, split)
            strategy_audit._same(b / a, D(factor.numerator) / D(factor.denominator), "SPY gross return")
            factors.append(factor)
            prior = close
        expected, target = strategy_audit._estimate("volatility", factors)
        strategy_audit._same(sigma, expected, "SPY volatility")
        require(weight == target, "Incorrect SPY volatility target")
        weights = dict.fromkeys(UNIVERSE, "0")
        weights.update(SPY=format(weight, "f"), BIL=format(1 - weight, "f"))
        return dict(weights=weights, statistic=str(sigma))
