"""P30.1 trailing SPY total-return filter, evaluated at the decision close."""

from decimal import Context, Decimal as D, localcontext
from fractions import Fraction
from itertools import pairwise

from quantlab import strategy_audit, strategy_rules
from quantlab.explore_multi import UNIVERSE
from quantlab.historian import require
from quantlab.research_engine import _amount, _date


def signal(window, lookback):
    """Use exactly one trailing window. The caller schedules the next close."""
    require(type(lookback) is int and lookback in (126, 63), "Unknown trend horizon")
    require(isinstance(window, dict) and window.keys() == UNIVERSE.keys()
            and all(isinstance(rows, list) and len(rows) == lookback + 1
                    and all(isinstance(row, dict) for row in rows) for rows in window.values()),
            "Expected a complete trend window")
    spy = window["SPY"]
    days = [r.get("date") for r in spy]
    require(all(a < b for a, b in pairwise(map(_date, days)))
            and all([r.get("date") for r in rows] == days for rows in window.values()),
            "Misaligned trend dates")
    levels = tuple(_amount(r.get("total_index"), computed=True) for r in spy)
    statistic, weight = strategy_rules.signal("momentum", levels, lookback=lookback)
    # The opening close anchors the interval. No distribution on that date is earned.
    with localcontext(Context(prec=80)):
        previous = _amount(spy[0].get("close"))
        require(previous > 0, "Invalid trend opening close")
        factors = []
        for i, row in enumerate(spy[1:], 1):
            close = _amount(row.get("close"))
            split = _amount(row.get("split"))
            cash = _amount(row.get("cash"))
            require(close > 0 and split > 0, "Invalid trend close or split")
            factors.append(Fraction(split) * (Fraction(close) + Fraction(cash)) / Fraction(previous))
            strategy_audit._same(levels[i] / levels[i-1], split * (close + cash) / previous, "trend interval")
            previous = close
        expected, target = strategy_audit._estimate("momentum", factors)
        strategy_audit._same(statistic, expected, "trend return")
        require(weight == target, "Incorrect trend target")
        weights = dict.fromkeys(UNIVERSE, "0")
        weights.update(SPY=format(weight, "f"), BIL=format(1 - weight, "f"))
        return dict(weights=weights, statistic=str(statistic))
