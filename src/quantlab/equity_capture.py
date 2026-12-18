"""P28.4 net participation in up and down months of rebalanced 80/20."""

from datetime import date
from decimal import Context, Decimal as D, localcontext
from itertools import groupby
from math import prod

from quantlab import allocation_stats, multi_audit, multi_stress, strategy_walk
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.strategy_audit import _same

_KEYS = (*(f"{style}_{weight}" for style in ("spy", "broad") for weight in range(40, 81, 10)),
         "equal", "passive")
_REFERENCE = "spy_80"
_TOLERANCE = D("1e-40")


def _months(days, marks, rows):
    """Use prior close, or starting cash for the entry month, including first-day trading costs."""
    returns = []
    start = 0
    year_end = marks[0]
    for _, month in groupby(days, key=lambda day: day[:7]):
        stop = start + len(list(month))
        factor = marks[stop] / marks[start]
        _same(factor, prod(1 + D(r["net_return"]) for r in rows[start:stop]), "monthly net return")
        returns.append(factor - 1)
        if len(returns) % 12 == 0:
            _same(prod(1 + r for r in returns[-12:]), marks[stop] / year_end, "annual linked growth")
            year_end = marks[stop]
        start = stop
    require(len(returns) == 72, "Expected six full years of monthly returns")
    _same(prod(1 + r for r in returns), marks[-1] / marks[0], "full linked growth")
    return returns


def _summary(rows, days, sessions, marks, linked, costs, turnover):
    # Preserve P27 measurement precision and the inception-window convention.
    length = multi_stress._LENGTH
    rolling = [dict(through=days[stop-1], total_return=multi_stress._growth(marks, linked, stop-length, stop))
               for stop in range(length, len(days)+1)]
    worst = min(range(len(rolling)), key=lambda i: D(rolling[i]["total_return"]))
    with localcontext(Context(prec=50)):
        risk = allocation_stats._risk(sessions, rows)
    account = dict(ledger_sha256=digest(json_bytes(rows)), ending_wealth_usd=str(marks[-1]),
                   cost_usd=str(costs), turnover=str(turnover),
                   total_return=multi_stress._growth(marks, linked, 0, len(days)),
                   max_drawdown=str(max(D(r["drawdown"]) for r in rows)),
                   worst_rolling_return=rolling[worst]["total_return"], worst_rolling_start=days[worst],
                   worst_rolling_through=rolling[worst]["through"], rolling=rolling,
                   stress=multi_stress._stress(days, marks, linked), **risk)
    multi_audit.account(rows, account)
    return account


def _compare(accounts, monthly):
    reference = accounts[_REFERENCE]
    base = monthly[_REFERENCE]
    up = [i for i, r in enumerate(base) if r > _TOLERANCE]
    down = [i for i, r in enumerate(base) if r < -_TOLERANCE]

    def capture(series, indices):
        # Keep negative capture when gains and losses go in opposite directions.
        if not indices:
            return None
        return str(sum(series[i] for i in indices) / sum(base[i] for i in indices))

    for key, account in accounts.items():
        account.update(wealth_gap_usd=str(D(account["ending_wealth_usd"]) - D(reference["ending_wealth_usd"])),
                       drawdown_relief=str(D(reference["max_drawdown"]) - D(account["max_drawdown"])),
                       upside_capture=capture(monthly[key], up), downside_capture=capture(monthly[key], down))
    return dict(up_months=len(up), down_months=len(down), flat_months=len(base) - len(up) - len(down))


def audit(case, ledgers):
    """Rebuild sign cohorts by calendar month from net changes, independently of mark ratios."""
    with localcontext(Context(prec=80)):
        def changes(rows):
            factors = {}
            for row in rows:
                month = row["date"][:7]
                factors[month] = factors.get(month, D(1)) * (1 + D(row["net_return"]))
            return {month: factor - 1 for month, factor in factors.items()}

        base = changes(ledgers["spy_80"])
        groups = {sign: [] for sign in ("up", "down", "flat")}
        for month, value in base.items():
            sign = "flat" if abs(value) <= D("1e-40") else "up" if value > 0 else "down"
            groups[sign].append(month)
        require(all(case[sign + "_months"] == len(months) for sign, months in groups.items()),
                "Incorrect benchmark month counts")
        benchmark = ledgers["spy_80"]
        loss = max(D(row["drawdown"]) for row in benchmark)
        for key, rows in ledgers.items():
            a = case["accounts"][key]
            series = changes(rows)
            require(series.keys() == base.keys(), "Unmatched comparison months")
            for sign in ("up", "down"):
                months = groups[sign]
                value = a[sign + "side_capture"]
                if not months:
                    require(value is None, "Expected unavailable capture")
                    continue
                require(value is not None, "Missing capture")
                expected = sum(series[m] for m in months) / sum(base[m] for m in months)
                _same(value, expected, sign + " capture")
            _same(a["wealth_gap_usd"], D(rows[-1]["wealth_usd"]) - D(benchmark[-1]["wealth_usd"]), "wealth gap")
            _same(a["drawdown_relief"], loss - max(D(r["drawdown"]) for r in rows), "drawdown relief")


def evaluate(ledgers, slip):
    """P27 account statistics plus ratios of arithmetic monthly returns in matched months."""
    require(isinstance(ledgers, dict) and set(ledgers) == set(_KEYS), "Expected all twelve equity accounts")
    require(slip in ("0", "10"), "Unknown equity slippage")
    days = [d for d in strategy_walk.sessions() if "2020-01-01" <= d <= "2025-12-31"]
    sessions = [date.fromisoformat(d) for d in days]
    calendar = xnys(sessions[0], sessions[-1])
    closes = [calendar.session_close(day).isoformat() for day in sessions]
    accounts, monthly = {}, {}
    with localcontext(Context(prec=80)):
        for key in _KEYS:
            rows = ledgers[key]
            marks, linked, costs, turnover = multi_stress._paths(rows, key, days, closes, slip)
            monthly[key] = _months(days, marks, rows)
            accounts[key] = _summary(rows, days, sessions, marks, linked, costs, turnover)
        counts = _compare(accounts, monthly)
    return dict(cost_bp=5 + int(slip), accounts=accounts, **counts)
