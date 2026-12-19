"""P35.2 switch horizons only at January fills, using the prior three full years."""

from decimal import Decimal, InvalidOperation

from quantlab import blend_execution, blend_orders, history_accounts
from quantlab.historian import require
from quantlab.portfolio import ordered_weights

CANDIDATES = ("relative_105", "relative_126", "relative_147")


def _winner(choice, year, years):
    require(isinstance(choice, dict) and type(choice.get("year")) is int and choice["year"] == year
            and choice.get("start") == years[year-3][0] and choice.get("through") == years[year-1][-1],
            "Unexpected three-year choice window")
    scores = choice.get("scores")
    require(isinstance(scores, dict) and scores.keys() == set(CANDIDATES)
            and all(isinstance(v, str) for v in scores.values()), "Expected three historical scores")
    try:
        values = {name: Decimal(scores[name]) for name in CANDIDATES}
    except InvalidOperation as exc:
        raise ValueError("Invalid historical score") from exc
    require(all(v.is_finite() and v > -1 for v in values.values()), "Invalid historical return")
    # max preserves the first tied candidate in shortest-to-longest order.
    winner = max(CANDIDATES, key=values.get)
    require(choice.get("winner") == winner, "Choice disagrees with training returns")
    return winner


def build(schedules, choices):
    """Return 216 monthly targets. Carry the blend through the training period."""
    require(isinstance(schedules, dict) and schedules.keys() == set(blend_execution.ACCOUNTS),
            "Expected eight P34 schedules")
    require(isinstance(choices, list) and len(choices) == 15, "Expected 15 January choices")
    years = {}
    months = {}
    for day in history_accounts.sessions():
        years.setdefault(int(day[:4]), []).append(day)
        months.setdefault(day[:7], day)
    selected = {year: _winner(c, year, years) for year, c in enumerate(choices, 2011)}
    # Rebuild all blend targets from that month's votes before trusting the warmup.
    for key, expected in blend_orders.build(schedules).items():
        require(schedules[key] == expected, "Different P34 blend")
    equal = schedules["equal"]
    require(isinstance(equal, dict) and equal.keys() == set(months.values()), "Missing control fills")
    for row in equal.values():
        ordered_weights(row)
    return {d: schedules[selected.get(int(d[:4]), "blend")][d].copy() for d in months.values()}
