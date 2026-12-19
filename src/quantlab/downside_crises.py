"""P32.2 historical loss windows on a continuing account."""

from bisect import bisect_left, bisect_right
from decimal import Context, Decimal as D, localcontext

from quantlab import history_accounts, history_periods
from quantlab.historian import require
from quantlab.research_engine import _ledger_number
from quantlab.strategy_audit import _same

WINDOWS = (
    ("2008", "2008-01-01", "2008-12-31"),
    ("2008–2009", "2008-01-01", "2009-12-31"),
    ("2020 Q1", "2020-01-01", "2020-03-31"),
    ("2022", "2022-01-01", "2022-12-31"),
    ("2025 Q2", "2025-04-01", "2025-06-30"),
)


def _event(window, days, marks, factors, costs):
    name, begin, end = window
    first, stop = bisect_left(days, begin), bisect_right(days, end)
    # P29 checks period returns and loss magnitudes against compounded daily changes.
    event = history_periods._period(name, first, stop, days, marks, factors, costs)
    del event["cost_usd"]
    # Index zero in marks holds cash. marks[first] precedes the first included close.
    peak = marks[first]
    worst = D(0)
    trough = recovery = None
    for i in range(first, stop):
        net = marks[i+1]
        peak = max(peak, net)
        loss = 1 - net / peak
        if loss > worst:
            worst, trough, recovery_peak = loss, i, peak
    _same(event["max_drawdown"], worst, "crisis loss")
    if trough is not None:
        # Use the peak of the first deepest loss, even if a later rally set a higher peak.
        recovery = next((days[i] for i in range(trough+1, len(days)) if marks[i+1] >= recovery_peak), None)
    return dict(event, trough=days[trough] if trough is not None else None, recovery=recovery)


def evaluate(rows, days):
    """Return local drawdowns with recovery observed through the final available close."""
    require(days == history_accounts.sessions(), "Unexpected crisis calendar")
    require(isinstance(rows, list) and len(rows) == len(days), "Incomplete crisis ledger")
    marks, factors, costs = [D(10000)], [], []
    with localcontext(Context(prec=80)):
        for day, row in zip(days, rows, strict=True):
            require(isinstance(row, dict) and row.get("date") == day, "Incorrect crisis date")
            balance = _ledger_number(row, "wealth_usd")
            factor = 1 + _ledger_number(row, "net_return")
            cost = _ledger_number(row, "cost_usd")
            require(balance > 0 and factor > 0, "Invalid crisis balance")
            _same(balance, marks[-1] * factor, "crisis daily balance")
            _same(balance + cost, _ledger_number(row, "wealth_before_costs_usd"), "crisis costs")
            marks.append(balance)
            factors.append(factor)
            costs.append(cost)
        return [_event(window, days, marks, factors, costs) for window in WINDOWS]
