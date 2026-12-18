"""P27.4 stress and rolling diagnostics on continuing multi-asset accounts."""

from bisect import bisect_left, bisect_right
from datetime import date
from decimal import Context, Decimal as D, localcontext

from quantlab import allocation_stats, strategy_walk
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.research_engine import _ledger_number
from quantlab.strategy_audit import _same

_KEYS = ("equal", "inverse", "parity", "benchmark", "passive")
_WINDOWS = (("2020 Q1", "2020-01-01", "2020-03-31"),
            ("2022", "2022-01-01", "2022-12-31"),
            ("2025 Q2", "2025-04-01", "2025-06-30"))
_LENGTH = 252


def _paths(rows, key, days, closes, slip):
    """Reconcile the balance path with gross marks and a separate net-return chain."""
    require(isinstance(rows, list) and len(rows) == len(days), "Incomplete multi-asset account")
    marks, linked = [D(10000)], [D(1)]
    peak = marks[0]
    costs = turnover = D(0)
    for i, row in enumerate(rows):
        action = "entry" if not i else (
            "rebalance" if key != "passive" and days[i-1][:7] != days[i][:7] else "hold")
        require(isinstance(row, dict) and row.get("date") == days[i] and row.get("action") == action
                and row.get("close_utc") == closes[i], "Incorrect multi-asset trade calendar")
        gross = _ledger_number(row, "wealth_before_costs_usd")
        net = _ledger_number(row, "wealth_usd")
        require(gross > 0 and net > 0, "Expected positive account values")
        _same(gross, marks[-1] * (1 + _ledger_number(row, "gross_return")), "multi-asset gross wealth")
        traded = _ledger_number(row, "traded_usd")
        require(traded >= 0, "Negative traded amount")
        if not i:
            _same(gross, marks[0], "entry cash")
            _same(traded, net, "entry purchases")
        elif action == "hold":
            require(not traded, "Trade outside multi-asset rebalance")
        fee, impact = traded * 5 / 10000, traded * D(slip) / 10000
        _same(_ledger_number(row, "fees_usd"), fee, "multi-asset fees")
        _same(_ledger_number(row, "slippage_usd"), impact, "multi-asset slippage")
        cost = _ledger_number(row, "cost_usd")
        _same(cost, fee + impact, "multi-asset trading cost")
        _same(net, gross - cost, "multi-asset net wealth")
        fraction = _ledger_number(row, "turnover")
        _same(fraction, traded / gross, "multi-asset turnover")
        costs += cost
        turnover += fraction
        linked.append(linked[-1] * (1 + _ledger_number(row, "net_return")))
        _same(linked[-1] * marks[0], net, "multi-asset linked wealth")
        peak = max(peak, net)
        _same(_ledger_number(row, "drawdown"), 1 - net / peak, "multi-asset daily loss")
        marks.append(net)
    return marks, linked, costs, turnover


def _growth(marks, linked, first, stop):
    # Marks and net factors both include a leading cash value, so index
    # first refers to the close immediately before the first included row.
    growth = marks[stop] / marks[first]
    _same(growth, linked[stop] / linked[first], "multi-asset interval growth")
    return str(growth - 1)


def _stress(days, marks, linked):
    result = []
    for name, begin, end in _WINDOWS:
        first, stop = bisect_left(days, begin), bisect_right(days, end)
        require(first < stop, "Missing multi-asset stress window")
        peak, loss = marks[first], D(0)
        for value in marks[first+1:stop+1]:
            peak = max(peak, value)
            loss = max(loss, 1 - value / peak)
        result.append(dict(name=name, start=days[first], through=days[stop-1],
                           total_return=_growth(marks, linked, first, stop), max_drawdown=str(loss)))
    return result


def evaluate(ledgers, slip):
    """Use each closing mark once. Only windows starting at inception include entry costs."""
    require(isinstance(ledgers, dict) and set(ledgers) == set(_KEYS), "Expected five multi-asset ledgers")
    require(slip in ("0", "10"), "Unknown multi-asset slippage")
    days = [d for d in strategy_walk.sessions() if "2020-01-01" <= d <= "2025-12-31"]
    sessions = [date.fromisoformat(d) for d in days]
    calendar = xnys(sessions[0], sessions[-1])
    closes = [calendar.session_close(d).isoformat() for d in sessions]
    accounts = {}
    with localcontext(Context(prec=80)):
        for key in _KEYS:
            rows = ledgers[key]
            marks, linked, costs, turnover = _paths(rows, key, days, closes, slip)
            rolling = [dict(through=days[stop-1], total_return=_growth(marks, linked, stop-_LENGTH, stop))
                       for stop in range(_LENGTH, len(days)+1)]
            worst = min(range(len(rolling)), key=lambda i: D(rolling[i]["total_return"]))
            with localcontext(Context(prec=50)):
                risk = allocation_stats._risk(sessions, rows)
            accounts[key] = dict(
                ledger_sha256=digest(json_bytes(rows)), ending_wealth_usd=str(marks[-1]),
                cost_usd=str(costs), turnover=str(turnover),
                total_return=_growth(marks, linked, 0, len(days)),
                max_drawdown=str(max(D(r["drawdown"]) for r in rows)),
                worst_rolling_return=rolling[worst]["total_return"], worst_rolling_start=days[worst],
                worst_rolling_through=rolling[worst]["through"], rolling=rolling,
                stress=_stress(days, marks, linked), **risk,
            )
    return dict(cost_bp=5 + int(slip), accounts=accounts)
