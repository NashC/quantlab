"""Independently derive fills by advancing holdings one session at a time."""

from datetime import date

import numpy as np

from quantlab import friction_audit
from quantlab.historian import require


def verify(panel, orders, band, selected, accounts):
    names = ["BIL", *sorted(set(panel)-{"BIL"})]
    days = [r["date"] for r in panel["BIL"]]
    levels = np.array([[float(r["total_index"]) for r in panel[k]] for k in names]).T
    targets = {}
    for i, day in enumerate(days):
        if not i or day[:7] != days[i-1][:7]:
            target = np.array([float(orders[day][k]) for k in names])
            # Total positive purchases equal half the absolute distance.
            trade = True
            if i and band:
                distance = np.maximum(target - holdings/holdings.sum(), 0).sum()
                trade = distance >= band/100
                if abs(distance - band/100) < 1e-12:
                    trade = boundary(panel, orders, days, last, i, band)
            require(trade == (day in selected), "Independent reset mismatch")
        else:
            trade = False
        if trade:
            last = i
            holdings = targets[i] = target
        else:
            holdings = holdings * (levels[i] / levels[i-1])
    require(len(targets) == len(selected), "Unexpected reset")
    windows = friction_audit.scoring_windows(list(map(date.fromisoformat, days)))
    for fee in friction_audit.FEES:
        friction_audit._account(levels, targets, fee, windows, accounts[str(fee)])


def boundary(panel, orders, days, last, i, band):
    """Resolve roundoff at the inclusive threshold by counting exact net purchases."""
    from fractions import Fraction as F
    held = {k:F(orders[days[last]][k]) * F(rows[i-1]["total_index"]) / F(rows[last]["total_index"])
            for k,rows in panel.items()}
    total = sum(held.values())
    purchases = sum(max(0, F(w)-held[k]/total) for k,w in orders[days[i]].items())
    return purchases >= F(band,100)


def timing(monthly, quarterly, result):
    """Reconcile daily return attribution against month-end wealth changes."""
    from math import log, fsum, isclose
    ends = {}
    for m,q in zip(monthly, quarterly, strict=True):
        ends[m["date"][:7]] = float(q["wealth_usd"]) / float(m["wealth_usd"])
    prev = ends["2010-12"]
    changes = {}
    for month, relative in ends.items():
        if month >= "2011":
            changes[month] = log(relative/prev)
            prev = relative
    def check(actual, expected):
        require(isclose(float(actual), expected, abs_tol=1e-12, rel_tol=1e-11), "Changed monthly attribution")
    values = list(changes.values())
    check(result["total"], fsum(values))
    for i,k in enumerate(("first","second","third")):
        check(result[k], fsum(values[i::3]))
    for k,extreme in (("best",max),("worst",min)):
        check(result[k]["gap"], extreme(values))
        check(result[k]["gap"], changes[result[k]["month"]])
