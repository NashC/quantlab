"""Independent checks on the pinned portfolio recommendations and return paths."""

from decimal import Context, Decimal as D, localcontext
from itertools import pairwise

import numpy as np

from quantlab import strategy_walk
from quantlab.historian import require
from quantlab.strategy_audit import _same


def targets(panel, orders):
    """Infer risk shares independently from splits, distributions and raw closes."""
    days = strategy_walk.sessions()
    assets = sorted(set(panel) - {"BIL"})
    fills = [i for i, day in enumerate(days) if day >= "2020" and days[i-1][:7] != day[:7]]
    require(len(orders) == len(fills) == 72, "Incorrect P27 decision count")
    with localcontext(Context(prec=60)):
        changes = np.array([[float(D(b["split"]) * (D(b["close"]) + D(b["cash"])) / D(a["close"]) - 1)
                             for a, b in pairwise(panel[s])] for s in assets])
    for i, d in zip(fills, orders, strict=True):
        require((d["start"], d["signal_date"], d["fill_date"]) == (days[i-252], days[i-1], days[i]),
                "Incorrect P27 forecast interval")
        # Index zero is the return ending on the second close.
        sample = np.cov(changes[:, i-253:i-1], ddof=1)
        require(np.isfinite(sample).all() and min(sample.diagonal()) > 0, "Invalid P27 covariance")
        cov = .8 * sample + .2 * np.diag(sample.diagonal())
        inv = 1 / np.sqrt(sample.diagonal())
        require(d["weights"].keys() == d["risk_shares"].keys() == {"equal", "inverse", "parity"},
                "Incomplete P27 methods")
        for method, weights in d["weights"].items():
            values = d["risk_shares"][method]
            require(set(values) == set(assets) and set(weights) == set(panel) and D(weights["BIL"]) == D(".2"),
                    "Incorrect P27 sleeves")
            w = np.array([float(weights[s]) for s in assets])
            require(min(w) > 0 and abs(w.sum() - .8) < 1e-12, "Incorrect P27 invested weight")
            shares = w * (cov @ w) / (w @ cov @ w)
            require(np.allclose([float(values[s]) for s in assets], shares, atol=1e-11, rtol=0),
                    "P27 risk shares disagree with raw prices")
            if method == "parity":
                require(np.allclose(shares, 1 / len(w), atol=1.1e-10, rtol=0), "Unequal P27 risk contributions")
            else:
                expected = .8 * inv / inv.sum() if method == "inverse" else .8 / len(w)
                require(np.allclose(w, expected, atol=1e-12, rtol=0), "Incorrect P27 portfolio targets")


def account(rows, evidence):
    """Check rolling wealth from net changes and stress losses from fresh peaks."""
    with localcontext(Context(prec=75)):
        dates = [r["date"] for r in rows]
        factors = [1 + D(r["net_return"]) for r in rows]
        rolling = evidence["rolling"]
        require([v["through"] for v in rolling] == dates[251:], "Incorrect P27 rolling dates")
        growth = D(1)
        for i, factor in enumerate(factors):
            growth *= factor
            if i >= 252:
                growth /= factors[i-252]
            if i >= 251:
                _same(rolling[i-251]["total_return"], growth - 1, "P27 rolling growth")
        worst = min(range(len(rolling)), key=lambda j: D(rolling[j]["total_return"]))
        require((evidence["worst_rolling_start"], evidence["worst_rolling_through"],
                 evidence["worst_rolling_return"]) == (dates[worst], dates[worst+251], rolling[worst]["total_return"]),
                "Incorrect worst P27 interval")
        intervals = [("2020-01", "2020-03"), ("2022-01", "2022-12"), ("2025-04", "2025-06")]
        for event, (begin, end) in zip(evidence["stress"], intervals, strict=True):
            indices = [i for i, day in enumerate(dates) if begin <= day[:7] <= end]
            require((event["start"], event["through"]) == (dates[indices[0]], dates[indices[-1]]),
                    "Incorrect P27 stress dates")
            peak = wealth = D(1)
            loss = D(0)
            for i in indices:
                wealth *= factors[i]
                peak = max(peak, wealth)
                loss = max(loss, 1 - wealth / peak)
            _same(event["total_return"], wealth - 1, "P27 stress growth")
            _same(event["max_drawdown"], loss, "P27 stress loss")
