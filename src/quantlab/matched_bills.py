"""P39.1 equal-weight comparators with matched or fixed Treasury bill reserves."""

from decimal import Context, Decimal as D, localcontext

from quantlab import dynamic_walk
from quantlab.general_orders import SCALE
from quantlab.historian import require
from quantlab.portfolio import ordered_weights


def validate(orders, *, omission=False):
    """Require the full study calendar and a stable investable universe."""
    days = [slot["fill_date"] for slot in dynamic_walk.schedule(dynamic_walk.sessions())]
    require(isinstance(orders, dict) and orders.keys() == set(days), "Unexpected monthly fills")
    first = orders[days[0]]
    require(isinstance(first, dict) and "BIL" in first and len(first) in ((9,) if omission else (10, 19)),
            "Expected nine or eighteen funds plus BIL")
    for row in orders.values():
        require(isinstance(row, dict) and row.keys() == first.keys(), "Unexpected holdings")
        ordered_weights(row)
        require(row["BIL"] >= D(".20"), "Insufficient reserve")
    return days, sorted(first.keys() - {"BIL"})


def allocate(symbols, reserve):
    """Split whole 1e-24 units equally, breaking ties by ticker."""
    tickers = sorted(symbols)
    require(len(tickers) in (9, 18) and len(set(tickers)) == len(tickers) and "BIL" not in tickers,
            "Unexpected risky holdings")
    require(isinstance(reserve, D) and reserve.is_finite() and D(".2") <= reserve <= 1,
            "Invalid reserve")
    with localcontext(Context(prec=50)):
        require(reserve == reserve.quantize(D("1e-24")), "Reserve exceeds target precision")
        units, extra = divmod(SCALE - int(reserve * SCALE), len(tickers))
        row = {name: D(units + (i < extra)) / SCALE for i, name in enumerate(tickers)}
        row["BIL"] = reserve
        ordered_weights(row)
        return row


def build(orders, fixed=None):
    """Keep each target's BIL weight unless a fixed reserve is supplied."""
    days, symbols = validate(orders)
    if fixed is not None:
        target = allocate(symbols, fixed)
        return {day: target.copy() for day in days}
    return {day: allocate(symbols, orders[day]["BIL"]) for day in days}
