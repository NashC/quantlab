"""P38.1 pool country and real-asset signals before charging trading costs."""

from decimal import Context, Decimal as D, ROUND_DOWN, localcontext

from quantlab import dynamic_walk
from quantlab.explore_general import GROUPS
from quantlab.historian import require
from quantlab.portfolio import ordered_weights

COMPONENTS = ("equal", "relative_126", "absolute", "volatility")
BASKETS = {key: GROUPS[key].split() for key in ("countries", "real_assets")}
UNIT = D("1e-24")


def _target(groups, day, strategies):
    # Each basket receives half the capital including its share of bills.
    # Round risky positions down so the residual never erodes the reserve.
    weights = {}
    for group, symbols in BASKETS.items():
        rows = [groups[group][name][day] for name in strategies]
        for symbol in symbols:
            pooled = sum(row[symbol] for row in rows) / (2 * len(rows))
            weights[symbol] = pooled.quantize(UNIT, rounding=ROUND_DOWN)
    weights["BIL"] = 1 - sum(weights.values())
    require(weights["BIL"] >= D(".20"), "Insufficient pooled reserve")
    ordered_weights(weights)
    return weights


def build(groups):
    """Return four standalone schedules, one equal mix and four omission cases."""
    require(isinstance(groups, dict) and groups.keys() == BASKETS.keys(), "Expected both P38 groups")
    days = [slot["fill_date"] for slot in dynamic_walk.schedule(dynamic_walk.sessions())]
    expected = set(days)
    for group, schedules in groups.items():
        require(isinstance(schedules, dict) and schedules.keys() == {*COMPONENTS, "adaptive", "combined"},
                "Expected all six P37 schedules")
        symbols = {*BASKETS[group], "BIL"}
        for schedule in schedules.values():
            require(isinstance(schedule, dict) and schedule.keys() == expected, "Unexpected monthly fills")
            for row in schedule.values():
                require(isinstance(row, dict) and row.keys() == symbols, "Unexpected group holdings")
                ordered_weights(row)
                require(row["BIL"] >= D(".2"), "Insufficient source reserve")
    cases = {name: (name,) for name in COMPONENTS}
    cases["mix"] = COMPONENTS
    for omit in COMPONENTS:
        cases["omit_" + omit] = tuple(name for name in COMPONENTS if name != omit)
    with localcontext(Context(prec=50)):
        return {key: {day: _target(groups, day, names) for day in days}
                for key, names in cases.items()}
