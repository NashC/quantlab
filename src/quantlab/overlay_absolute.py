"""P37.3 move relative momentum picks that fail to beat bills into BIL."""

from decimal import Context, Decimal, localcontext
from fractions import Fraction

from quantlab import dynamic_walk, general_orders
from quantlab.historian import require
from quantlab.portfolio import ordered_weights


def build(panel, orders, *, risky_count=9):
    """Keep the original weight only for strict outperformance over 126 intervals."""
    expected = general_orders.build(panel, risky_count=risky_count)["relative_126"]
    require(isinstance(orders, dict) and orders.keys() == expected.keys(), "Missing P36 orders")
    days = dynamic_walk.sessions()
    positions = {day: i for i, day in enumerate(days)}
    result = {}
    with localcontext(Context(prec=50)):
        for day, original in expected.items():
            row = orders[day]
            require(isinstance(row, dict) and all(isinstance(v, Decimal) and v.is_finite()
                                                  for v in row.values()) and row == original,
                    "Changed P36 selection")
            end = positions[day] - 1
            start = end - 126
            require(start >= 0, "Insufficient history")

            def growth(symbol):
                series = panel[symbol]
                return Fraction(series[end]["total_index"]) / Fraction(series[start]["total_index"])

            # Compare exact endpoint ratios, independently of rank tie rounding.
            hurdle = growth("BIL")
            target = row.copy()
            for symbol, weight in row.items():
                if symbol != "BIL" and weight and growth(symbol) <= hurdle:
                    target[symbol] = Decimal(0)
                    target["BIL"] += weight
            ordered_weights(target)
            result[day] = target
    return result
