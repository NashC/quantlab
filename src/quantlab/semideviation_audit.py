"""P51.3 independent monthly downside weights from total-return index levels."""

from decimal import Context, Decimal as D, localcontext

from quantlab import history_accounts, lag_execution
from quantlab.general_orders import SCALE
from quantlab.historian import require
from quantlab.portfolio import ordered_weights
from quantlab.research_engine import _amount


def verify(panel, orders):
    """Check the 126 close-to-close returns ending before each rebalance."""
    require(isinstance(panel, dict) and panel.keys() in (lag_execution.BONDS, lag_execution.GLOBAL),
            "Invalid P51 universe")
    days = history_accounts.sessions()
    first = {}
    for i, day in enumerate(days):
        first.setdefault(day[:7], i)
    require(isinstance(orders, dict) and orders.keys() == {days[i] for i in first.values()},
            "Invalid P51 monthly calendar")
    with localcontext(Context(prec=90)):
        losses = {}
        for name, rows in panel.items():
            require(isinstance(rows, list) and len(rows) == len(days) and all(
                isinstance(row, dict) and row.get("date") == day for row, day in zip(rows, days)
            ), "Invalid P51 session calendar")
            levels = [_amount(row.get("total_index"), computed=True) for row in rows]
            require(min(levels) > 0, "Invalid P51 total index")
            if name != "BIL":
                losses[name] = [((a - b) / a) ** 2 if b < a else D(0)
                                for a, b in zip(levels, levels[1:])]

        for i in first.values():
            target = orders[days[i]]
            require(isinstance(target, dict) and target.keys() == panel.keys(), "Invalid P51 holdings")
            ordered_weights(target)
            require(target["BIL"] == D(".2"), "Invalid P51 reserve")
            # losses[j] ends at close j+1. The common sqrt(126) cancels in normalization.
            sums = {k: sum(series[i-127:i-1]) if i >= 127 else 0 for k, series in losses.items()}
            scores = ({k: 1 / value.sqrt() for k, value in sums.items()}
                      if all(sums.values()) else dict.fromkeys(losses, D(1)))
            total = sum(scores.values())
            budget = 4 * SCALE // 5
            quotas = {k: budget * score / total for k, score in scores.items()}
            extras = budget - sum(map(int, quotas.values()))
            priority = sorted(quotas, key=lambda k: (int(quotas[k]) - quotas[k], k))
            for rank, k in enumerate(priority):
                require(target[k] * SCALE == int(quotas[k]) + (rank < extras),
                        f"Independent P51 weight mismatch for {k} on {days[i]}")
