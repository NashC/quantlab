"""P25 checks using self-financing holdings and uncompressed daily marks."""

from datetime import date
from decimal import Context, Decimal as D, localcontext
from itertools import pairwise

from quantlab.historian import require
from quantlab.strategy_audit import _same
from quantlab.transfer_audit import _factor, _net


def _fixed(panel, symbol, start, weight, rate, marks, summary):
    # Reconstruct the two sleeves from raw terms without using engine orders.
    asset = bills = exposure = cost = turnover = D(0)
    dates = panel[symbol]
    for i, value in enumerate(marks, start):
        if i == start:
            gross = D(10000)
            net = gross / (1 + rate)
        else:
            exposure += asset / (asset + bills)
            asset *= _factor(dates[i - 1], dates[i])
            bills *= _factor(panel["BIL"][i - 1], panel["BIL"][i])
            gross = asset + bills
            if dates[i]["date"][:7] == dates[i - 1]["date"][:7]:
                _same(value, gross, "fixed hold")
                continue
            net = _net(asset, bills, weight, rate)
        new = weight * net
        traded = abs(new - asset) + abs(net - new - bills)
        cost += rate * traded
        turnover += traded / gross
        asset, bills = new, net - new
        _same(value, net, "fixed rebalance")
    _same(summary["cost_usd"], cost, "fixed cost")
    _same(summary["turnover"], turnover, "fixed turnover")
    _same(summary["mean_weight"], exposure / (len(marks) - 1), "fixed exposure")


def _measure(marks, start, stop):
    peak = initial = marks[start - 1] if start else D(10000)
    worst = D(1)
    for value in marks[start:stop]:
        if value >= peak:
            peak = value
        else:
            worst = min(worst, value / peak)
    return marks[stop - 1] / initial, 1 - worst


def _compare(period, paths, dates, start, stop, counts=None):
    require((period["start"], period["through"]) == (dates[start], dates[stop - 1]),
            "Incorrect allocation interval")
    growth, loss = _measure(paths["ewma"], start, stop)
    for key, pair in period["pairs"].items():
        alternative, decline = _measure(paths[key], start, stop)
        gap, relief = growth / alternative - 1, decline - loss
        _same(pair["relative_growth"], gap, "daily growth comparison")
        _same(pair["drawdown_relief"], relief, "daily drawdown comparison")
        recent = gap > D("1e-40") or relief > D("1e-40")
        other = gap < D("-1e-40") or relief < D("-1e-40")
        outcome = (("tie", "control"), ("ewma", "tradeoff"))[recent][other]
        require(pair["outcome"] == outcome, "Incorrect allocation outcome")
        if counts is not None:
            counts[key][outcome] += 1


def verify(panel, symbol, slip, ledgers, summaries, analysis):
    """Cross-check all 74 intervals without the monthly high/low shortcut."""
    start = next(i for i, r in enumerate(panel[symbol]) if r["date"] >= "2017-01-01")
    dates = [r["date"] for r in panel[symbol][start:]]
    days = (date.fromisoformat(dates[-1]) - date.fromisoformat(dates[0])).days
    bounds = [0] + [i for i, (a, b) in enumerate(pairwise(dates), 1) if a[:7] != b[:7]] + [len(dates)]
    require(len(bounds) == 109, "Unexpected allocation calendar")
    with localcontext(Context(prec=75)):
        paths = {key: [D(row["wealth_usd"]) for row in rows] for key, rows in ledgers.items()}
        rate = D(5 + int(slip)) / 10000
        for key, marks in paths.items():
            summary = summaries[key]
            if key.startswith("fixed_"):
                _fixed(panel, symbol, start, D(key[6:]) / 100, rate, marks, summary)
            returns = [b / a - 1 for a, b in pairwise(marks)]
            n = len(returns)
            mean = sum(returns) / n
            vol = (sum((r - mean)**2 for r in returns) * 252 / (n - 1)).sqrt()
            growth, loss = _measure(marks, 0, len(dates))
            _same(summary["volatility"], vol, "daily volatility")
            _same(summary["cagr"], (growth.ln() * D("365.25") / days).exp() - 1, "calendar growth")
            _same(summary["max_drawdown"], loss, "daily loss")
        _compare(analysis["full"], paths, dates, 0, len(dates))
        counts = {k: dict(control=0, ewma=0, tradeoff=0, tie=0) for k in paths if k != "ewma"}
        for i, window in enumerate(analysis["windows"]):
            _compare(window, paths, dates, bounds[i], bounds[i + 36], counts)
        require(analysis["rolling_counts"] == counts, "Incorrect rolling outcome counts")
