"""P30.3 fixed four-fund momentum sleeve with a 20% BIL reserve."""

from decimal import Context, Decimal as D, localcontext
from fractions import Fraction

from quantlab.explore_multi import UNIVERSE
from quantlab.historian import require
from quantlab.research_engine import _amount, _date
from quantlab.strategy_audit import _same


def _score(rows):
    """Check every interval against raw terms before ranking the trailing return."""
    opening = close = _amount(rows[0].get("close"))
    base = index = _amount(rows[0].get("total_index"), computed=True)
    require(close > 0 and index > 0, "Invalid momentum opening level")
    # Start with one share after the opening close. Only later events change
    # the share count. Reinvest each distribution at the ex-date close.
    shares = Fraction(1)
    for row in rows[1:]:
        prior, prior_index = close, index
        close = _amount(row.get("close"))
        index = _amount(row.get("total_index"), computed=True)
        cash = _amount(row.get("cash"))
        split = _amount(row.get("split"))
        require(close > 0 and index > 0 and split > 0, "Invalid momentum price or action")
        _same(index / prior_index, split * (close + cash) / prior, "relative momentum daily growth")
        if split != 1:
            shares *= Fraction(split)
        if cash:
            shares *= 1 + Fraction(cash) / Fraction(close)

    growth = shares * Fraction(close) / Fraction(opening)
    _same(index / base, D(growth.numerator) / D(growth.denominator), "relative momentum window")
    # Round the exact ratio once, half-even. A serialized index can otherwise
    # move a true half-step across the ranking boundary.
    return D(round((growth - 1) * 10**12)).scaleb(-12)


def signal(window, lookback):
    """Rank all eleven non-reserve funds at the last completed close, even in a falling market."""
    require(type(lookback) is int and lookback in (63, 126), "Expected 63 or 126 momentum intervals")
    require(isinstance(window, dict) and window.keys() == UNIVERSE.keys(), "Expected the full P30 universe")
    scores = {}
    days = None
    with localcontext(Context(prec=80)):
        for symbol in sorted(window):
            rows = window[symbol]
            require(isinstance(rows, list) and len(rows) == lookback + 1 and all(isinstance(r, dict) for r in rows),
                    "Incomplete relative momentum window")
            dates = [r.get("date") for r in rows]
            if days is None:
                days = dates
                sessions = [_date(d) for d in days]
                require(sessions == sorted(set(sessions)), "Unordered relative momentum window")
            require(dates == days, "Mismatched relative momentum dates")
            if symbol != "BIL":
                scores[symbol] = _score(rows)

        selected = sorted(scores, key=lambda s: (-scores[s], s))[:4]
        weights = {s: "0.2" if s == "BIL" or s in selected else "0" for s in sorted(window)}
        return dict(weights=weights, scores={s: format(v, "f") for s, v in scores.items()}, selected=selected)
