"""P31.1 fixed neighboring signal horizons on the P30 monthly schedule."""

from decimal import Context, Decimal as D, localcontext
from itertools import pairwise
from math import prod

from quantlab import dynamic_relative, dynamic_walk, research_engine, strategy_audit, strategy_rules
from quantlab.explore_multi import UNIVERSE
from quantlab.historian import require
from quantlab.research_actions import growth

GRID = {"trend": (105, 126, 147), "volatility": (42, 63, 84), "relative": (105, 126, 147)}


def _weights(rule, n, window, factors):
    weights = dict.fromkeys(sorted(UNIVERSE), D(0))
    if rule == "relative":
        scores = {s: dynamic_relative._score(rows) for s, rows in window.items() if s != "BIL"}
        for s, score in scores.items():
            # Check even the unselected ranks by multiplying raw daily growth factors.
            require(score * 10**12 == round((prod(factors[s]) - 1) * 10**12), "Wrong rank score")
        for s in sorted(scores, key=lambda s: (-scores[s], s))[:4]:
            weights[s] = D(".2")
        weights["BIL"] = D(".2")
    else:
        kind = "momentum" if rule == "trend" else "volatility"
        levels = tuple(D(r["total_index"]) for r in window["SPY"])
        stat, target = strategy_rules.signal(kind, levels, lookback=n)
        expected, checked = strategy_audit._estimate(kind, factors["SPY"])
        strategy_audit._same(stat, expected, "trailing statistic")
        require(target == checked, "Incorrect SPY target")
        weights.update(SPY=target, BIL=1 - target)
    return weights


def orders(panel, days):
    """Return all nine mandates, including primary settings, for the same 216 fills."""
    require(isinstance(panel, dict) and panel.keys() == UNIVERSE.keys(), "Missing P31 instruments")
    slots = dynamic_walk.schedule(days)
    raw = {}
    for symbol, rows in panel.items():
        research_engine.validate_rows(rows)
        require([row["date"] for row in rows] == days, "Changed P31 calendar")
        if symbol != "BIL":
            raw[symbol] = [growth(D(a["close"]), D(b["close"]), D(b["cash"]), D(b["split"]))
                           for a, b in pairwise(rows)]
    positions = {day: i for i, day in enumerate(days)}
    result = {f"{rule}_{n}": {} for rule, horizons in GRID.items() for n in horizons}
    with localcontext(Context(prec=80)):
        for slot in slots:
            day = slot["fill_date"]
            i = positions[day]
            require(i > 147 and days[i-1] == slot["signal_date"], "Incomplete prior history")
            for rule, horizons in GRID.items():
                for n in horizons:
                    # Factor j ends on close j+1. The last included close is i-1.
                    start = i - n - 1
                    window = {s: rows[start:i] for s, rows in panel.items()}
                    factors = {s: series[start:i-1] for s, series in raw.items()}
                    result[f"{rule}_{n}"][day] = _weights(rule, n, window, factors)
    return result
