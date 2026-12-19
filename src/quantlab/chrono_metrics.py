"""P35.3 score a continuing account over five chronological three-year windows."""

from bisect import bisect_left
from datetime import date
from decimal import Context, Decimal as D, localcontext
from math import prod

from quantlab import history_accounts
from quantlab.historian import require
from quantlab.research_engine import _ledger_number
from quantlab.strategy_audit import _same


def evaluate(rows):
    """Count the first session's return and trades from the preceding year's last close."""
    days = history_accounts.sessions()
    require(isinstance(rows, list) and len(rows) == len(days), "Expected complete P35 ledger")
    with localcontext(Context(prec=80)):
        marks, turnover = [D(10000)], [D(0)]
        for day, row in zip(days, rows, strict=True):
            require(isinstance(row, dict) and day == row.get("date"), "Incorrect P35 session")
            value = _ledger_number(row, "wealth_usd")
            factor = 1 + _ledger_number(row, "net_return")
            traded = _ledger_number(row, "turnover")
            require(value > 0 and factor > 0 and traded >= 0, "Invalid P35 balance or turnover")
            _same(value, marks[-1] * factor, "P35 net balance")
            marks.append(value)
            turnover.append(turnover[-1] + traded)

        def window(year, end):
            first = bisect_left(days, str(year))
            stop = bisect_left(days, str(end + 1))
            elapsed = (date.fromisoformat(days[stop-1]) - date.fromisoformat(days[first-1])).days
            growth = marks[stop] / marks[first]
            peak, loss = marks[first], D(0)
            for value in marks[first+1:stop+1]:
                peak = max(peak, value)
                loss = max(loss, 1 - value / peak)
            return dict(cagr=str(growth ** (D("365.25") / elapsed) - 1),
                        total_return=str(growth - 1), max_drawdown=str(loss),
                        turnover=str(turnover[stop] - turnover[first]))

        full = window(2011, 2025)
        parts = {f"{y}–{y+2}": window(y, y+2) for y in range(2011, 2026, 3)}
        _same(prod(1 + D(p["total_return"]) for p in parts.values()),
              1 + D(full["total_return"]), "P35 linked windows")
        _same(sum(D(p["turnover"]) for p in parts.values()), D(full["turnover"]), "P35 turnover")
        return {"2011–2025": full, **parts}
