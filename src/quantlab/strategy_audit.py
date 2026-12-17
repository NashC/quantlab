"""Independent P19 signal timing, allocation and fold checks on screened raw terms."""

from decimal import Context, Decimal as D, localcontext
from fractions import Fraction as F
from itertools import groupby, pairwise
from math import prod

from quantlab.historian import require


def _same(observed, expected, label):
    # Published marks and signal statistics use 50 significant digits.
    require(abs(D(observed) - expected) <= D("1e-40") * max(1, abs(expected)),
            f"Strategy audit mismatch in {label}")


def _estimate(rule, factors):
    if rule == "momentum":
        growth = prod(factors)
        return D(growth.numerator) / D(growth.denominator) - 1, D(".8") if growth > 1 else D(0)
    # Exact second moment of gross returns, independent of the signal's
    # centered sum of squares and rounded total-return index.
    require(rule == "volatility", "Unknown strategy audit rule")
    n = len(factors)
    variance = (sum(x*x for x in factors) - sum(factors)**2 / n) * 252 / (n - 1)
    sigma = (D(variance.numerator) / D(variance.denominator)).sqrt()
    weight = min(D(".8"), D(".10") / sigma) if sigma else D(".8")
    return sigma, weight.quantize(D("1e-12"))


def _signals(rows, result):
    # Locate month ends from the input dates, without using the frozen
    # schedule or the production signal and lookback functions.
    rule = result["rule"]
    days = [r["date"] for r in rows]
    factors = [F(b["split"]) * (F(b["close"]) + F(b["cash"])) / F(a["close"])
               for a, b in pairwise(rows)]
    months = [list(g) for _, g in groupby(range(len(days)), lambda i: days[i][:7])]
    period = 252 if rule == "momentum" else 63
    expected = {}
    for old, new in pairwise(months):
        signal, fill = old[-1], new[0]
        if days[fill][:4] < "2017":
            continue
        start = signal - period
        require(start >= 0, "Missing strategy audit history")
        measure, weight = _estimate(rule, factors[start:signal])
        expected[days[fill]] = days[start], days[signal], measure, weight
    require([d["fill_date"] for d in result["decisions"]] == list(expected), "Incorrect strategy fill dates")
    for decision in result["decisions"]:
        start, signal, measure, weight = expected[decision["fill_date"]]
        require((decision["window_start"], decision["signal_date"]) == (start, signal),
                "Incorrect strategy signal window")
        _same(decision["statistic"], measure, "raw return statistic")
        require(D(decision["spy_weight"]) == weight, "Incorrect strategy target")
    return {day: item[-1] for day, item in expected.items()}


def _scope(rows, previous, summary, *, cost_bp=D(5)):
    require((summary["start"], summary["through"]) == (rows[0]["date"], rows[-1]["date"]),
            "Incorrect strategy summary dates")
    initial = peak = wealth = D(previous["wealth_usd"]) if previous else D(10000)
    costs = turnover = drawdown = exposure = D(0)
    intervals = 0
    for row in rows:
        if previous:
            exposure += D(previous["sleeves"]["SPY"]["after_usd"]) / wealth
            intervals += 1
        traded = sum(abs(D(x["trade_usd"])) for x in row["sleeves"].values())
        turnover += traded / (wealth * (1 + D(row["gross_return"])))
        costs += traded * cost_bp / 10000
        wealth *= 1 + D(row["net_return"])
        peak = max(peak, wealth)
        drawdown = max(drawdown, 1 - wealth / peak)
        previous = row
    expected = dict(ending_wealth_usd=wealth, total_return=wealth / initial - 1,
                    max_drawdown=drawdown, cost_usd=costs, turnover=turnover,
                    mean_spy_weight=exposure / intervals)
    for key, value in expected.items():
        _same(summary[key], value, key)


def verify(panel, result):
    """Check decisions against raw prices, then tie those decisions to both accounts."""
    with localcontext(Context(prec=80)):
        targets = _signals(panel["SPY"], result)
        days = [r["date"] for r in panel["SPY"] if r["date"][:4] >= "2017"]
        for name in ("strategy", "benchmark"):
            rows = result["ledgers"][name]
            require([r["date"] for r in rows] == days, "Strategy audit calendar mismatch")
            fills = targets if name == "strategy" else {days[0]: D(".8")}
            for i, row in enumerate(rows):
                day = row["date"]
                expected = "entry" if not i else "rebalance" if day in fills else "hold"
                require(row["action"] == expected, "Strategy audit trade timing mismatch")
                if day in fills:
                    _same(row["sleeves"]["SPY"]["weight"], fills[day], "post-fill exposure")
            _scope(rows, None, result["summary"][name])
            groups = groupby(rows, lambda r: int(r["date"][:4]))
            previous = None
            for (year, group), fold in zip(groups, result["folds"], strict=True):
                require(year == fold["year"], "Incorrect strategy fold year")
                part = list(group)
                _scope(part, previous, fold[name])
                previous = part[-1]
