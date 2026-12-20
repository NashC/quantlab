"""P51.2 Monthly inverse downside deviation targets with a fixed bill reserve."""
from decimal import Context, Decimal as D, localcontext

from quantlab import general_orders, history_accounts, lag_execution, matched_bills
from quantlab.historian import require
from quantlab.research_engine import _amount

WINDOW = 126


def _target(losses, i, equal):
    # The opening row is a baseline. Fill i has only i-1 earned returns.
    if i <= WINDOW:
        return equal.copy()
    scores = {}
    for symbol, squares in losses.items():
        mean_square = sum(squares[i-WINDOW:i]) / WINDOW
        if not mean_square:
            return equal.copy()
        scores[symbol] = 1 / mean_square.sqrt()
    # Express every score on a common integer scale before distributing
    # the final 1e-24 units by largest remainder, breaking ties by ticker.
    places = -min(value.as_tuple().exponent for value in scores.values())
    return general_orders._allocate({k: int(v.scaleb(places)) for k, v in scores.items()})


def build(panel):
    """Use 126 total returns through the prior close, with a zero downside threshold."""
    require(isinstance(panel, dict) and panel.keys() in (lag_execution.BONDS, lag_execution.GLOBAL),
            "Unexpected downside basket")
    days = history_accounts.sessions()
    losses = {}
    with localcontext(Context(prec=65)):
        for symbol in sorted(panel):
            rows = panel[symbol]
            require(isinstance(rows, list) and len(rows) == len(days) and all(
                isinstance(row, dict) and row.get("date") == day for row, day in zip(rows, days)
            ), "Unexpected downside calendar")
            if symbol == "BIL":
                continue
            require(rows[0].get("total_return") is None, "Unexpected opening return")
            squares = [D(0)]
            for row in rows[1:]:
                change = _amount(row.get("total_return"), computed=True)
                require(change > -1, "Invalid downside return")
                squares.append(min(D(0), change) ** 2)
            losses[symbol] = squares
        equal = matched_bills.allocate(losses, D("0.2"))
        return {day: _target(losses, i, equal) for i, day in enumerate(days)
                if not i or day[:7] != days[i-1][:7]}
