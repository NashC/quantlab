"""Verify selection from raw events and risk from an independent return series."""
from decimal import Decimal as D
from fractions import Fraction as F
from itertools import groupby
from math import prod
from statistics import stdev

from quantlab.historian import require
from quantlab.rotation_dates import years


def _audit_sizing(actual, spec, factors, funds, start, stop):
    """Cross-check decimal allocations using raw returns and a damped Newton solve."""
    import numpy as np
    samples = np.array([[float(v-1) for v in factors[k][start:stop]] for k in funds])
    cov = np.atleast_2d(np.cov(samples, ddof=1))
    x = 1/np.sqrt(np.diag(cov))
    if spec["allocation"] == "risk_parity":
        matrix = .8*cov + .2*np.diag(np.diag(cov))
        for _ in range(100):
            gradient = matrix@x - 1/x
            if np.max(np.abs(x*gradient)) < 1e-11:
                break
            direction = np.linalg.solve(matrix + np.diag(1/x**2), gradient)
            step = 1.0
            while np.min(x-step*direction) <= 0 and step > 1e-10:
                step *= .5
            require(step > 1e-10, "Unstable risk budget")
            x -= step*direction
        require(np.max(abs(x*(matrix@x)-1)) < 1e-9, "Risk budget failed independent check")
    x /= x.sum()
    equity = np.array([s in spec["equities"] for s in funds])
    cap = spec["equity_cap_pct"]/100
    if x[equity].sum() > cap:
        x[equity] *= cap/x[equity].sum()
    target = dict(zip(funds, x, strict=True), BIL=1-x.sum())
    require(set(actual) == {*spec["symbols"], "BIL"} and sum(map(F, actual.values())) == 1
            and sum(F(actual[k]) for k in spec["equities"]) <= F(spec["equity_cap_pct"],100)
            and all(v >= 0 and (k in target or v == 0)
                    and abs(float(v)-target.get(k,0)) < 1e-10 for k,v in actual.items()),
            "Independent sizing mismatch")


def schedules(panel, spec, orders, entry):
    names = spec["symbols"]
    days = [row["date"] for row in panel["BIL"]]
    factors = {}
    defense = spec.get("defense","none") != "none"
    rolling = spec.get("allocation") == "minimum_variance"
    for name in names + (["BIL"] if defense or rolling else []):
        rows = panel[name]
        factors[name] = [F(b["split"])*(F(b["close"])+F(b["cash"]))/F(a["close"])
                         for a, b in zip(rows, rows[1:])]
    months = 3 if spec["frequency"] == "quarterly" else 1
    fills = [i for i,d in enumerate(days) if d >= entry and days[i-1][:7] != d[:7]
             and (int(d[5:7])-1) % months == 0]
    first_year, last_year = years(spec)
    expected_months = [f"{year}-{month:02d}" for year in range(first_year, last_year+1)
                       for month in range(1, 13, months)]
    require(fills and days[fills[0]] == entry and fills[0] >= 253 and
            [days[i][:7] for i in fills] == expected_months and days[-1][:7] == f"{last_year}-12",
            "Unexpected rotation window or first fill")
    dates = {days[i] for i in fills}
    require(set(orders["strategy"]) == set(orders["monthly"]) == dates and
            set(orders["benchmark"]) == {entry}, "Changed rotation dates")
    for i in fills:
        start = i-1-spec["lookback"]
        require(start >= 0, "Insufficient lookback")
        gains = {s: prod(factors[s][start:i-1]) for s in names}
        winners = sorted(names, key=gains.get, reverse=True)[:spec["top_n"]]
        for label, schedule in orders.items():
            if days[i] not in schedule:
                continue
            funds = winners if label == "strategy" else names
            actual = schedule[days[i]]
            if label == "strategy" and defense:
                from quantlab import rotation_rules, studio_defense
                base = rotation_rules.base_weights(panel, funds, i, spec)
                studio_defense.audit(actual, base, spec, factors, start, i-1)
                actual = base
            if label == "strategy" and rolling:
                from quantlab import studio_rolling
                studio_rolling.audit(actual, spec, factors, funds, start, i-1)
                continue
            if label == "strategy" and spec.get("allocation", "equal") != "equal":
                _audit_sizing(actual, spec, factors, funds, start, i-1)
                continue
            eq = set(funds) & set(spec["equities"])
            share = F(1, len(funds))
            cap = F(spec["equity_cap_pct"], 100)
            expected = {s: min(share, cap/len(eq)) if s in eq else share if s in funds else F(0)
                        for s in names}
            expected["BIL"] = 1-sum(expected.values())
            require(actual.keys() == expected.keys() and sum(map(F,actual.values())) == 1
                    and sum(F(actual[s]) for s in eq) <= cap
                    and all(abs(F(actual[k])-v) <= F(len(names),10**24) for k,v in expected.items()),
                    "Changed ranks or allocation")


def risk(rows, result):
    lengths = [sum(1 for _ in group) for underwater, group in
               groupby(rows, lambda row: D(row["drawdown"]) > 0) if underwater]
    ongoing = lengths[-1] if D(rows[-1]["drawdown"]) > 0 else 0
    sigma = stdev(D(r["net_return"]) for r in rows)*D(252).sqrt()
    require(result["longest"] == max(lengths, default=0) and result["open_sessions"] == ongoing
            and abs(D(result["volatility"])-sigma) < D("1e-35"), "Changed rotation risk")
