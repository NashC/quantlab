"""P29.3 measure the continuing 2008–2025 accounts, including the entry-year stress."""

from datetime import date
from decimal import Context, Decimal as D, localcontext
from math import prod

from quantlab import equity_capture, multi_stress
from quantlab.calendar import xnys
from quantlab.historian import require
from quantlab.strategy_audit import _same


def _entry_year(rows, marks, linked, stop):
    """Include initial trading costs and the full final close of 2008."""
    loss = max(D(row["drawdown"]) for row in rows[:stop])
    growth = multi_stress._growth(marks, linked, 0, stop)
    peak = wealth = D(1)
    worst = D(0)
    for row in rows[:stop]:
        wealth *= 1 + D(row["net_return"])
        peak = max(wealth, peak)
        worst = max(worst, 1 - wealth / peak)
    _same(growth, wealth - 1, "2008 return")
    _same(loss, worst, "2008 drawdown")
    return dict(name="2008", start=rows[0]["date"], through=rows[stop-1]["date"],
                total_return=growth, max_drawdown=str(loss))


def audit_summary(rows, account):
    """Check the reported loss episode from recorded drawdowns and absolute balances."""
    with localcontext(Context(prec=80)):
        balances = [D(10000), *(D(row["wealth_usd"]) for row in rows)]
        dates = ["initial_cash", *(row["date"] for row in rows)]
        losses = [D(row["drawdown"]) for row in rows]
        trough = losses.index(max(losses)) + 1
        high = max(balances[:trough+1])
        peak = next(i for i in range(trough, -1, -1) if balances[i] == high)
        recovery = next((dates[i] for i in range(trough+1, len(balances)) if balances[i] >= high), None)
        _same(account["max_drawdown"], 1 - balances[trough] / high, "maximum loss")
        require((account["peak"], account["trough"], account["recovery"]) == (dates[peak], dates[trough], recovery),
                "Incorrect peak, trough or recovery")
        elapsed = (date.fromisoformat(dates[-1]) - date.fromisoformat(dates[1])).days
        growth = balances[-1] / balances[0]
        _same(account["total_return"], growth - 1, "total return")
        _same((1 + D(account["cagr"])) ** (D(elapsed) / D("365.25")), growth, "annual growth")


def evaluate(ledgers, slip, days):
    """Use the P28 benchmark and capture convention on all 216 calendar months."""
    require(isinstance(ledgers, dict) and ledgers.keys() == set(equity_capture._KEYS),
            "Expected all twelve P29 accounts")
    return measure(ledgers, slip, days)


def measure(ledgers, slip, days):
    """Shared full-calendar diagnostics for P29 and P30 with the same monthly benchmark."""
    require("spy_80" in ledgers, "Missing monthly benchmark")
    require(slip in ("0", "10"), "Unknown P29 slippage")
    first, last = date(2008, 1, 2), date(2025, 12, 31)
    calendar = xnys(first, last)
    sessions = [s.date() for s in calendar.sessions_in_range(first, last)]
    require(days == [s.isoformat() for s in sessions], "Expected complete P29 calendar")
    closes = [calendar.session_close(s).isoformat() for s in sessions]
    # Endpoints index marks, including initial cash at index zero.
    ends = [i for i in range(1, len(days)) if days[i-1][:7] != days[i][:7]] + [len(days)]
    require(len(ends) == 216, "Missing P29 months")
    accounts, monthly = {}, {}
    with localcontext(Context(prec=80)):
        for key in ledgers:
            rows = ledgers[key]
            marks, linked, costs, turnover = multi_stress._paths(rows, key, days, closes, slip)
            returns = [D(multi_stress._growth(marks, linked, start, stop))
                       for start, stop in zip([0] + ends[:-1], ends, strict=True)]
            _same(prod(1 + r for r in returns), marks[-1] / marks[0], "P29 monthly growth")
            monthly[key] = returns
            # P28 verifies every rolling interval and all three later stress periods
            # against daily net changes. Only the worst rolling interval is published.
            account = equity_capture._summary(rows, days, sessions, marks, linked, costs, turnover)
            audit_summary(rows, account)
            del account["rolling"]
            account["stress"].insert(0, _entry_year(rows, marks, linked, ends[11]))
            accounts[key] = account
        counts = equity_capture._compare(accounts, monthly)
    case = dict(cost_bp=5 + int(slip), accounts=accounts, **counts)
    equity_capture.audit(case, ledgers)
    return case
