"""P47.2 independently reprice selected orders at the nth close of each month."""
from datetime import date

import numpy as np

from quantlab import friction_audit, history_accounts
from quantlab.historian import require
from quantlab.portfolio import ordered_weights


def verify(panel, orders, selected, lag, account):
    """Rebuild from total indices, counting sessions within each calendar month."""
    require(type(lag) is int and lag in (0, 1, 5), "Invalid P47 session delay")
    require("BIL" in panel and len(panel) in (10, 19), "Unexpected P47 basket")
    names = ["BIL", *sorted(set(panel) - {"BIL"})]
    sessions = history_accounts.sessions()
    require(all([r["date"] for r in panel[k]] == sessions for k in names), "Changed P47 calendar")
    days = list(map(date.fromisoformat, sessions))
    months = {}
    for i, d in enumerate(days):
        months.setdefault((d.year, d.month), []).append(i)
    first = {sessions[indices[0]]: indices for indices in months.values()}
    require(orders.keys() == first.keys(), "Invalid P47 monthly schedule")
    require(isinstance(selected, (set, frozenset)) and sessions[0] in selected and selected <= first.keys(),
            "Invalid P47 selected dates")
    targets = {}
    for day, indices in first.items():
        weights = orders[day]
        require(weights.keys() == panel.keys(), "Incomplete P47 target")
        ordered_weights(weights)
        if day in selected:
            # Entry stays at inception. All other shifts must stay within the signal month.
            i = 0 if day == sessions[0] else indices[lag]
            targets[i] = np.array([float(weights[k]) for k in names])
    levels = np.array([[float(r["total_index"]) for r in panel[k]] for k in names]).T
    require(np.isfinite(levels).all() and (levels > 0).all(), "Invalid P47 index")
    friction_audit._account(levels, targets, 5, friction_audit.scoring_windows(days), account)
