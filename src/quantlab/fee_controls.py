"""P43.2 compare monthly and selective bond trading with quarterly controls."""

from decimal import Decimal as D

from quantlab import band_orders, bond_omit, matched_bills
from quantlab.historian import require
from quantlab.portfolio import ordered_weights


def build(panel, orders):
    """Return complete monthly targets and the actual reset dates for each rule."""
    require(isinstance(panel, dict) and panel.keys() == {*bond_omit.FUNDS, "BIL"},
            "Expected the full P42 bond universe")
    # Also validates all opening weights and every session in the source panel.
    selected = band_orders.build(panel, orders, 20)
    months = sorted(orders)
    quarters = {d for d in months if d[5:7] in ("01", "04", "07", "10")}
    require(len(months) == 216 and len(quarters) == 72 and months[0] in quarters,
            "Incomplete P43 calendar")
    result = {"monthly": (orders, set(months)), "selective": (orders, selected)}
    targets = {
        "agg": dict(dict.fromkeys(panel, D(0)), AGG=D(".8"), BIL=D(".2")),
        "equal": matched_bills.allocate(bond_omit.FUNDS, D(".2")),
        "fixed": matched_bills.allocate(bond_omit.FUNDS, D(".3")),
    }
    for name, target in targets.items():
        ordered_weights(target)
        result[name] = ({day: target.copy() for day in months}, quarters.copy())
    return result
