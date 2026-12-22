"""Defensive rules applied only to the active portfolio, after its equity cap.

Estimate a constant-weight basket at the new base weights (including any BIL),
using n daily total returns through the session before the fill. This hypothetical
basket estimates the signal only. It does not incur daily trades in the ledger.

Trend keeps the base above its n-session mean level, otherwise shifting to BIL.
Volatility scales non-BIL weights down by target / annualized sample volatility,
never borrowing. BIL earns its own return, so realized volatility can differ.
"""
from decimal import Context, Decimal as D, ROUND_DOWN, localcontext
from statistics import stdev

from quantlab.historian import require
from quantlab.portfolio import ordered_weights
from quantlab.research_engine import _amount


def _settings(base, spec):
    ordered_weights(base)
    require(base.keys() == {*spec["symbols"], "BIL"}, "Unexpected defense portfolio")
    n = spec["lookback"]
    method = spec["defense"]
    require(type(n) is int and n in (63, 126, 252) and method in ("trend", "volatility"),
            "Invalid defense settings")
    if method == "volatility":
        rate = spec.get("target_pct")
        require(type(rate) is int and 1 <= rate <= 50, "Invalid annual volatility target")
    else:
        require("target_pct" not in spec, "Trend has no volatility target")
    return n


def apply(panel, weights, index, spec):
    """Use completed intervals only. Round released fractions toward BIL."""
    n = _settings(weights, spec)
    require(type(index) is int and index > n and panel.keys() == weights.keys()
            and all(index < len(rows) for rows in panel.values()), "Incomplete defense window")
    with localcontext(Context(prec=80)):
        daily = [D(0)] * n
        for name, weight in weights.items():
            if weight == 0:
                continue
            levels = [_amount(r["total_index"], computed=True)
                      for r in panel[name][index-n-1:index]]
            require(min(levels) > 0, "Nonpositive defense level")
            for t, (a,b) in enumerate(zip(levels, levels[1:])):
                daily[t] += weight * (b-a)/a
        if spec["defense"] == "trend":
            value, total = D(1), D(0)
            for move in daily:
                value *= 1 + move
                total += value
            # Treat differences beneath the stored index precision as ties.
            scale = D(int(n*value > total*(1+D("1e-35"))))
        else:
            sigma = stdev(daily)*D(252).sqrt()
            scale = min(D(1), D(spec["target_pct"])/(100*sigma)) if sigma else D(1)
        if scale == 1:
            return weights.copy()
        output = {s:(v*scale).quantize(D("1e-24"), rounding=ROUND_DOWN)
                  for s,v in weights.items() if s != "BIL"}
        output["BIL"] = 1-sum(output.values())
        ordered_weights(output)
        return output


def audit(actual, base, spec, factors, start, stop):
    """Independently reconstruct the trigger from raw action-adjusted price ratios."""
    n = _settings(base, spec)
    ordered_weights(actual)
    active = [s for s in base if base[s]]
    require(start >= 0 and stop-start == n and actual.keys() == base.keys()
            and all(s in factors and len(factors[s]) >= stop for s in active),
            "Incomplete defense audit")
    with localcontext(Context(prec=90)):
        ratios = []
        for t in range(start,stop):
            value = D(0)
            for s in active:
                factor = factors[s][t]
                require(factor > 0, "Nonpositive defense growth")
                value += base[s]*factor.numerator/factor.denominator
            ratios.append(value)
        if spec["defense"] == "trend":
            # Express the previous n-1 closes in units of the final close.
            level = total = D(1)
            for ratio in reversed(ratios[1:]):
                level /= ratio
                total += level
            fraction = D(int(total*(1+D("1e-35")) < n))
        else:
            variance = (n*sum(v*v for v in ratios)-sum(ratios)**2)*252/(n*(n-1))
            target = D(spec["target_pct"])/100
            fraction = (target**2/variance).sqrt() if variance > target**2 else D(1)
        for s in base:
            if s == "BIL":
                continue
            expected = base[s]*fraction
            require((fraction != 1 or actual[s] == base[s])
                    and actual[s] <= base[s] and -D("1e-24") <= actual[s]-expected <= D("1e-35")
                    and (fraction != 0 or not actual[s]), "Independent defense mismatch")
