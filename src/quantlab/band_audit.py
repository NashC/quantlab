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
            trade = not i or np.maximum(target - holdings/holdings.sum(), 0).sum() >= band/100
            require(trade == (day in selected), "Independent reset mismatch")
        else:
            trade = False
        if trade:
            holdings = targets[i] = target
        else:
            holdings = holdings * (levels[i] / levels[i-1])
    require(len(targets) == len(selected), "Unexpected reset")
    windows = friction_audit.scoring_windows(list(map(date.fromisoformat, days)))
    for fee in friction_audit.FEES:
        friction_audit._account(levels, targets, fee, windows, accounts[str(fee)])
