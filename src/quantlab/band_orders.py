"""P41.1 monthly reset decisions from weights observable at the prior close."""

from fractions import Fraction

from quantlab import history_accounts, matched_bills
from quantlab.historian import require
from quantlab.research_engine import _amount


def build(panel, orders, threshold, *, omission=False):
    """Return fill dates when half the L1 distance reaches the percentage band."""
    require(type(threshold) is int and threshold in (0, 5, 10, 20), "Invalid percentage band")
    fills, risky = matched_bills.validate(orders, omission=omission)
    symbols = ["BIL", *risky]
    require(isinstance(panel, dict) and panel.keys() == set(symbols), "Unexpected band universe")
    days = history_accounts.sessions()
    indices = {day: i for i, day in enumerate(days)}
    require(fills == [day for i, day in enumerate(days) if not i or day[:7] != days[i-1][:7]],
            "Unexpected first-of-month calendar")
    levels = {}
    for key, rows in panel.items():
        require(isinstance(rows, list) and len(rows) == len(days) and all(
            isinstance(row, dict) and row.get("date") == day for row, day in zip(rows, days)
        ), "Unexpected band price calendar")
        levels[key] = [_amount(row.get("total_index"), computed=True) for row in rows]
        require(min(levels[key]) > 0, "Nonpositive band price")

    last = fills[0]
    selected = {last}
    for day in fills[1:]:
        start, end = indices[last], indices[day] - 1
        # Fully invested resets make the post-cost account value a common
        # factor. It cancels from the drifted weights, even with trading costs.
        held = {k: Fraction(orders[last][k]) * Fraction(levels[k][end]) / Fraction(levels[k][start])
                for k in symbols}
        gross = sum(held.values())
        # Compare exact fractions before normalization so equality triggers a trade.
        distance = sum(abs(held[k] - gross * Fraction(orders[day][k])) for k in symbols)
        if 50 * distance >= threshold * gross:
            selected.add(day)
            last = day
    return selected
