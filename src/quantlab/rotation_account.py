"""P61.1. Execute a frozen long-only allocation schedule and audit every close."""

from datetime import date
from decimal import Context, Decimal as D, localcontext

from quantlab import momentum_verify, research_engine, rotation_dates
from quantlab.calendar import xnys
from quantlab.historian import require
from quantlab.portfolio import Rebalance, _account_marks, ordered_weights


def ledger(panel, orders, fee_bp, *, spec=None):
    """Invest $10,000 at entry. Existing positions earn returns through the fill close.

    All symbols, including zero positions and BIL, must appear on every order.
    The caller owns signal provenance and the selection of trading dates.
    """
    require(type(fee_bp) is int and 0 <= fee_bp <= 100, "Expected whole basis points in [0, 100]")
    require(isinstance(panel, dict) and 3 <= len(panel) <= 12 and "BIL" in panel
            and all(isinstance(s, str) for s in panel), "Expected BIL and two to eleven ETFs")
    symbols = tuple(sorted(panel))
    first_year, last_year = rotation_dates.years(spec)
    start, end = date.fromisoformat(rotation_dates.sessions(spec)[0]), date(last_year, 12, 31)
    calendar = xnys(start, end)
    stamps = calendar.sessions_in_range(start, end)
    days = [stamp.date().isoformat() for stamp in stamps]
    first = next(i for i, stamp in enumerate(stamps) if stamp.year == first_year)
    entry = days[first]
    require(first >= 253 and entry == rotation_dates.entry(spec), "Invalid rotation entry")
    require(isinstance(orders, dict) and entry in orders and orders.keys() <= set(days[first:]),
            "Expected entry and only eligible closing sessions")
    fills = {}
    for day, weights in orders.items():
        names, vector = ordered_weights(weights)
        require(names == symbols, "Every order must cover the complete panel")
        fills[date.fromisoformat(day)] = vector

    require(all(isinstance(series, list) and len(series) == len(days)
                and all(isinstance(row, dict) and row.get("date") == day
                        for row, day in zip(series, days)) for series in panel.values()),
            "Incomplete rotation calendar")
    _, inputs = research_engine._inputs(panel, symbols)
    with localcontext(Context(prec=50)):
        marks, _ = _account_marks(inputs[first:], symbols, fills[date.fromisoformat(entry)],
                                  Rebalance.BUY_AND_HOLD, D(10000), D(fee_bp), fill_targets=fills)
        rows = [research_engine._entry(mark, D(fee_bp)/10000, D(0)) for mark in marks]

    # Independent of engine vectorization and index ratios. Rebuild returns
    # from raw terms, then solve costs on both legs using the original orders.
    with localcontext(Context(prec=90)):
        growth = {}
        for s in symbols:
            factors = momentum_verify._reconstruct(panel[s], days, s)
            growth[s] = [D(f.numerator) / f.denominator for f in factors]
        timeline = [(i, days[i], calendar.session_close(stamps[i]).isoformat())
                    for i in range(first, len(days))]
        momentum_verify._check(rows, "Rotation", D(fee_bp)/10000, orders, panel, growth, timeline)
    return rows
