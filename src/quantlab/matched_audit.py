"""Reprice P39 using prior-close covariance and a separate trading-cost solver."""

import numpy as np

from quantlab.historian import require
from quantlab.mix_audit import verify_cases


def risk_weight(excess, weights):
    covariance = np.cov(excess)
    basket = np.std(excess.mean(axis=0), ddof=1)
    variance = weights @ covariance @ weights
    if basket < 1e-15:
        positive = np.std(weights @ excess) > 1e-15
        return (.8 if positive else 0.), bool(positive), True
    ratio = np.sqrt(max(0., variance)) / basket
    return min(.8, ratio), bool(ratio > .8 + 1e-12), False


def verify(signals, panel, schedules, accounts, stats):
    names = ["BIL", *sorted(set(panel)-{"BIL"})]
    days = [r["date"] for r in panel["BIL"]]
    prices = np.array([[float(r["total_index"]) for r in signals[k]] for k in names])
    dates = {row["date"]:i for i,row in enumerate(signals["BIL"])}
    changes = np.diff(prices) / prices[:,:-1]
    levels = prices[:, [dates[d] for d in days]].T
    start = next(i for i,d in enumerate(days) if d >= "2011")
    targets = {name:{} for name in schedules}
    capped = flat = 0
    for i, day in enumerate(days):
        if i and day[:7] == days[i-1][:7]:
            continue
        j = dates[day]
        trailing = changes[:,j-64:j-1]
        mix = np.array([float(schedules["mix"][day][k]) for k in names])
        weight, hit, zero = risk_weight(trailing[1:] - trailing[0], mix[1:])
        capped += hit
        flat += zero
        targets["mix"][i] = mix
        for name, reserve in (("equal", .2), ("fixed", .3), ("bills", mix[0]), ("risk", 1-weight)):
            expected = np.full(len(names), (1-reserve)/(len(names)-1))
            expected[0] = reserve
            actual = [float(schedules[name][day][k]) for k in names]
            require(np.max(abs(expected-actual)) < 1e-10, "Changed benchmark weight")
            targets[name][i] = expected
    require(stats == dict(fills=len(targets["mix"]), capped=capped, flat=flat), "Changed risk counts")
    for name, orders in targets.items():
        verify_cases(days, levels, orders, accounts[name], start)
