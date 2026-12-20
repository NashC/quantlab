"""P48.1 Reconsider each monthly reset from the last actual delayed fill."""
from fractions import Fraction

from quantlab import history_accounts, lag_execution, matched_bills
from quantlab.historian import require
from quantlab.research_engine import _amount


def build(panel, orders, lag):
    """Select decision dates at an inclusive 20% band, leaving execution to P47."""
    require(type(lag) is int and lag in lag_execution.LAGS, "Invalid feedback lag")
    months, risky = matched_bills.validate(orders)
    symbols = {"BIL", *risky}
    require(isinstance(panel, dict) and panel.keys() == symbols
            and symbols in (lag_execution.BONDS, lag_execution.GLOBAL), "Unexpected feedback basket")
    days = history_accounts.sessions()
    first = {day: i for i, day in enumerate(days) if not i or days[i-1][:7] != day[:7]}
    require(list(first) == months, "Unexpected decision calendar")
    levels = {}
    for symbol, rows in panel.items():
        require(isinstance(rows, list) and len(rows) == len(days) and all(
            isinstance(row, dict) and row.get("date") == day for row, day in zip(rows, days)
        ), "Unexpected feedback price calendar")
        levels[symbol] = [_amount(row.get("total_index"), computed=True) for row in rows]
        require(min(levels[symbol]) > 0, "Nonpositive feedback index")

    last, filled = months[0], 0
    selected = {last}
    for day in months[1:]:
        prior = first[day] - 1
        require(filled <= prior, "Overlapping delayed orders")
        # The previous post-cost wealth cancels when computing weights.
        # Use the target from the decision and the index from the actual fill.
        held = {s: Fraction(orders[last][s]) * Fraction(levels[s][prior]) / Fraction(levels[s][filled])
                for s in symbols}
        total = sum(held.values())
        distance = sum(abs(held[s] - total * Fraction(orders[day][s])) for s in symbols)
        if 5 * distance >= 2 * total:
            selected.add(day)
            last, filled = day, first[day] + lag
    return selected
