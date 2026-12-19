"""P39.2 Match trailing excess volatility with an unlevered equal basket."""

from decimal import Context, Decimal as D, InvalidOperation, ROUND_DOWN, localcontext

from quantlab import dynamic_walk, matched_bills
from quantlab.historian import require

LIMIT = D(".80")


def _dispersion(values):
    # n times the sum of squared deviations. Center on the first observation
    # before summing so that a constant series gives exactly zero.
    delta = [v - values[0] for v in values]
    return len(values) * sum(x*x for x in delta) - sum(delta)**2


def _match(levels, symbols, target, end):
    active, basket = [], []
    for j in range(end-63, end):
        bills = levels["BIL"][j] / levels["BIL"][j-1]
        excess = [levels[k][j] / levels[k][j-1] - bills for k in symbols]
        active.append(sum(target[k]*x for k, x in zip(symbols, excess, strict=True)))
        basket.append(sum(excess))
    # The same sample correction and annualization cancel in the ratio.
    # The basket above is a sum, so undo its scale on the numerator.
    a, b = _dispersion(active) * len(symbols)**2, _dispersion(basket)
    if not b:
        return (LIMIT if a else D(0)), bool(a), True
    # Ignore arithmetic dust at the cap boundary. Keep 24 guard digits
    # beyond the allocation precision before truncating the risky weight.
    fraction = (a / b).sqrt().quantize(D("1e-48"))
    return min(LIMIT, fraction).quantize(D("1e-24"), rounding=ROUND_DOWN), fraction > LIMIT, False


def build(signals, orders):
    """Use 63 returns ending one close before each fill, including bill returns."""
    fills, symbols = matched_bills.validate(orders)
    days = dynamic_walk.sessions()
    positions = {day: i for i, day in enumerate(days)}
    require(signals.keys() == {*symbols, "BIL"}, "Unexpected risk panel holdings")
    levels = {}
    for k, rows in signals.items():
        require([row["date"] for row in rows] == days, "Unexpected risk calendar")
        try:
            series = [D(row["total_index"]) for row in rows]
        except (KeyError, TypeError, InvalidOperation) as exc:
            raise ValueError("Missing or malformed risk index") from exc
        require(all(x.is_finite() and x > 0 for x in series), "Invalid risk index")
        levels[k] = series

    result, stats = {}, dict(fills=len(fills), capped=0, flat=0)
    with localcontext(Context(prec=80)):
        for day in fills:
            end = positions[day]
            require(end >= 64, "Incomplete trailing risk history")
            fraction, capped, flat = _match(levels, symbols, orders[day], end)
            result[day] = matched_bills.allocate(symbols, 1 - fraction)
            stats["capped"] += int(capped)
            stats["flat"] += int(flat)
    return result, stats
