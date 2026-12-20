"""P42.2 descriptive calendar-year omissions from realized bond returns."""

from datetime import date
from decimal import Context, Decimal as D, localcontext

from quantlab import history_accounts
from quantlab.historian import require
from quantlab.research_engine import _ledger_number
from quantlab.strategy_audit import _same


def _score(intervals, omitted):
    value = peak = D(1)
    loss = D(0)
    elapsed = 0
    for year, days, factor in intervals:
        if year == omitted:
            continue
        value *= factor
        elapsed += days
        peak = max(value, peak)
        loss = max(loss, 1 - value / peak)
    return value ** (D("365.25") / elapsed) - 1, loss


def evaluate(monthly, selective):
    """Remove one year at a time without rerunning signals or trades.

    Each retained close keeps its net return and elapsed days since the original
    preceding close. Link these intervals across the gap with a continuous peak.
    Positive growth and drawdown differences favor selective rebalancing.
    """
    days = history_accounts.sessions()
    require(all(isinstance(rows, list) and len(rows) == len(days) for rows in (monthly, selective)),
            "Expected complete bond ledgers")
    with localcontext(Context(prec=80)):
        intervals = [[], []]
        balances = [D(10000), D(10000)]
        previous = None
        for day, m, s in zip(days, monthly, selective, strict=True):
            close = date.fromisoformat(day)
            for j, row in enumerate((m, s)):
                require(isinstance(row, dict) and row.get("date") == day, "Incorrect bond session")
                wealth = _ledger_number(row, "wealth_usd")
                factor = 1 + _ledger_number(row, "net_return")
                require(wealth > 0 and factor > 0, "Invalid bond balance or return")
                _same(wealth, balances[j] * factor, "bond net balance")
                balances[j] = wealth
                if close.year >= 2011:
                    intervals[j].append((close.year, (close - previous).days, factor))
            previous = close

        results = {}
        for year in range(2011, 2026):
            growth, loss = _score(intervals[0], year)
            other_growth, other_loss = _score(intervals[1], year)
            results[str(year)] = dict(growth=str(other_growth - growth), relief=str(loss - other_loss))
        return results
