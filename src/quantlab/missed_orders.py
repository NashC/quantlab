"""P50.1 Recompute monthly decisions after one missed P48 reset."""
from fractions import Fraction
from functools import cache

from quantlab import feedback_orders, history_accounts
from quantlab.historian import require


def build(panel, orders, selected, lag):
    """Return complete decision schedules keyed by the one forced missed date."""
    require(isinstance(selected, (set, frozenset)) and selected == feedback_orders.build(panel, orders, lag),
            "Unexpected P48 baseline")
    days = history_accounts.sessions()
    first = {day: i for i, day in enumerate(days) if day in orders}
    entry = days[0]
    targets = {day: {k: Fraction(w) for k, w in weights.items()} for day, weights in orders.items()}

    @cache
    def reset(last, day):
        # A full fill fixes weights. Only the latest successful decision and
        # its execution date matter for the next prior-close drift calculation.
        filled = first[last] + lag if last != entry else 0
        prior = first[day] - 1
        require(filled <= prior, "Pending reset at decision time")
        held = {k: targets[last][k] * Fraction(rows[prior]["total_index"]) /
                Fraction(rows[filled]["total_index"]) for k, rows in panel.items()}
        total = sum(held.values())
        distance = sum(abs(held[k] - total * targets[day][k]) for k in panel)
        return 5 * distance >= 2 * total

    scenarios = {}
    for missed in sorted(selected):
        if missed < "2011-01-01":
            continue
        revised = {day for day in selected if day < missed}
        last = max(revised)
        for day in first:
            if day > missed and reset(last, day):
                revised.add(day)
                last = day
        scenarios[missed] = revised
    return scenarios
