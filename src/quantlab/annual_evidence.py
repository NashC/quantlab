"""P26.4 full-history and calendar-year comparisons of continuing ETF/BIL accounts."""

from datetime import date
from decimal import Context, Decimal as D, localcontext
from itertools import groupby
from math import prod

from quantlab import allocation_stats, allocation_tradeoffs, strategy_walk, transfer_evidence, transfer_forecast
from quantlab.historian import require
from quantlab.research_engine import _ledger_number
from quantlab.strategy_audit import _same

_CONTROLS = ("initial", "ewma", "passive")


def _pairs(accounts):
    def metrics(key):
        account = accounts[key]
        return 1 + D(account["total_return"]), D(account["max_drawdown"])

    pairs = {}
    for key in _CONTROLS:
        # P25's first argument is the candidate. Here the forecast is a control.
        pair = allocation_tradeoffs._pair(metrics("annual"), metrics(key))
        if pair["outcome"] == "ewma":
            pair["outcome"] = "annual"
        pairs[key] = pair
    return pairs


def _year(rows, first, stop):
    # Include the first session's net return from prior close (or original cash).
    initial = peak = D(rows[first - 1]["wealth_usd"]) if first else D(10000)
    growth, loss = D(1), D(0)
    for row in rows[first:stop]:
        wealth = D(row["wealth_usd"])
        peak = max(peak, wealth)
        loss = max(loss, 1 - wealth / peak)
        growth *= 1 + D(row["net_return"])
    ratio = wealth / initial
    _same(growth, ratio, "calendar year growth")
    return dict(total_return=str(ratio - 1), max_drawdown=str(loss))


def _summary(symbol, key, slip, rows, days, sessions):
    require(isinstance(rows, list) and len(rows) == len(days) and
            all(isinstance(r, dict) and r.get("date") == d for r, d in zip(rows, days, strict=True)),
            "Expected complete annual comparison sessions")
    prior = D(10000)
    for i, row in enumerate(rows):
        expected = "entry" if i == 0 else (
            "rebalance" if key != "passive" and days[i][:7] != days[i-1][:7] else "hold")
        require(row.get("action") == expected, "Incorrect annual trade calendar")
        traded = _ledger_number(row, "traded_usd")
        _same(_ledger_number(row, "fees_usd"), traded * 5 / 10000, "annual fee")
        _same(_ledger_number(row, "slippage_usd"), traded * D(slip) / 10000, "annual slippage")
        gross = _ledger_number(row, "wealth_before_costs_usd")
        gross_factor = 1 + _ledger_number(row, "gross_return")
        require(gross_factor > 0, "Expected positive pre-trade wealth")
        _same(gross, prior * gross_factor, "annual gross wealth")
        cost = _ledger_number(row, "cost_usd")
        _same(cost, traded * (5 + D(slip)) / 10000, "annual trade cost")
        prior = _ledger_number(row, "wealth_usd")
        _same(prior, gross - cost, "annual post-trade wealth")
    account = transfer_evidence._account(symbol, key, slip, rows, days)
    summary = {k: v for k, v in account["summary"].items() if k not in ("start", "through")}
    with localcontext(Context(prec=50)):
        risk = allocation_stats._risk(sessions, rows)
    return dict(ledger_sha256=account["ledger_sha256"], **summary, **risk)


def _audit_period(ledgers, accounts, pairs, start, stop):
    # Rebuild each interval from daily net changes, without using closing
    # balances inside the window or the P25 comparison classifier.
    stats = {}
    for key, rows in ledgers.items():
        growth = peak = D(1)
        loss = D(0)
        for row in rows[start:stop]:
            growth *= 1 + D(row["net_return"])
            peak = max(peak, growth)
            loss = max(loss, (peak - growth) / peak)
        stats[key] = growth, loss
        _same(accounts[key]["total_return"], growth - 1, "annual linked return")
        _same(accounts[key]["max_drawdown"], loss, "annual linked drawdown")
    require(set(pairs) == set(_CONTROLS), "Incomplete annual controls")
    for key in _CONTROLS:
        gap = (stats["annual"][0] - stats[key][0]) / stats[key][0]
        relief = stats[key][1] - stats["annual"][1]
        _same(pairs[key]["relative_growth"], gap, "annual growth gap")
        _same(pairs[key]["drawdown_relief"], relief, "annual drawdown gap")
        wins = gap > D("1e-40") or relief > D("1e-40")
        loses = gap < D("-1e-40") or relief < D("-1e-40")
        expected = (("tie", "control"), ("annual", "tradeoff"))[wins][loses]
        require(pairs[key]["outcome"] == expected, "Incorrect annual comparison outcome")


def evaluate(symbol, slip, ledgers):
    """Compare annual sizing against each control. Positive gaps favor annual sizing."""
    require(symbol in transfer_forecast.SYMBOLS and slip in ("0", "10"), "Unknown annual ETF or cost")
    require(isinstance(ledgers, dict) and ledgers.keys() == {"annual", *_CONTROLS},
            "Expected four annual comparison accounts")
    days = [d for d in strategy_walk.sessions() if "2020-01-01" <= d <= "2025-12-31"]
    sessions = [date.fromisoformat(d) for d in days]
    with localcontext(Context(prec=80)):
        accounts = {k: _summary(symbol, k, slip, ledgers[k], days, sessions) for k in ("annual", *_CONTROLS)}
        years, first = [], 0
        for year, group in groupby(sessions, lambda d: d.year):
            stop = first + len(list(group))
            if year == 2020:
                require(ledgers["annual"][:stop] == ledgers["initial"][:stop],
                        "Annual and initial allocations differ before the first update")
            metrics = {k: _year(ledgers[k], first, stop) for k in accounts}
            years.append(dict(year=year, accounts=metrics, pairs=_pairs(metrics)))
            _audit_period(ledgers, metrics, years[-1]['pairs'], first, stop)
            first = stop
        require([y["year"] for y in years] == list(range(2020, 2026)), "Expected six scoring years")
        for key, summary in accounts.items():
            growth = prod(1 + D(y["accounts"][key]["total_return"]) for y in years)
            _same(10000 * growth, D(summary["ending_wealth_usd"]), "linked calendar years")
        full = _pairs(accounts)
        _audit_period(ledgers, accounts, full, 0, len(days))
        return dict(cost_bp=5 + int(slip), accounts=accounts, full=full, years=years)
