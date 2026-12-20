"""P40.3 audit trading frequency from calendar boundaries and total indices."""

from bisect import bisect_left
from datetime import date

import numpy as np

from quantlab import history_accounts, mix_audit
from quantlab.general_gaps import FULL, WINDOWS
from quantlab.historian import require

FEES = (5, 15, 30)


def _resets(days, months):
    # The first observed close in each calendar period, independent of the
    # execution engine's monthly order filter.
    seen = {}
    for i, day in enumerate(days):
        seen.setdefault((day.year, (day.month - 1) // months), i)
    return tuple(seen.values())


def _account(levels, targets, fee, windows, account):
    marks, costs, turnover, bills = mix_audit.reconstruct(levels, targets, fee / 10000, 0)
    start = windows[FULL][0]
    check = mix_audit.check
    check(account["cost_usd"], costs[start:].sum())
    check(account["mean_bil"], bills[start:].mean())
    require(account["periods"].keys() == windows.keys(), "Missing P40 periods")
    for label, (left, right, elapsed) in windows.items():
        row = account["periods"][label]
        path = marks[left-1:right]
        factor = path[-1] / path[0]
        check(row["total_return"], factor - 1)
        check(row["cagr"], factor ** (365.25 / elapsed) - 1)
        check(row["max_drawdown"], 1 - np.min(path / np.maximum.accumulate(path)))
        check(row["turnover"], turnover[left:right].sum())
    return marks, costs, turnover, bills


def verify(panel, schedules, accounts):
    """Reprice every continuing account, including the first trade in each window."""
    require(schedules.keys() == accounts.keys() == {"mix", "bills", "fixed"}, "Missing P40 portfolios")
    require("BIL" in panel and len(panel) in (10, 19), "Invalid P40 basket")
    symbols = ["BIL", *sorted(set(panel) - {"BIL"})]
    sessions = history_accounts.sessions()
    require(all([r["date"] for r in panel[k]] == sessions for k in symbols), "Changed P40 calendar")
    levels = np.array([[float(r["total_index"]) for r in panel[k]] for k in symbols]).T
    require(np.isfinite(levels).all() and (levels > 0).all(), "Invalid P40 prices")
    days = list(map(date.fromisoformat, sessions))
    resets = {"monthly": _resets(days, 1), "quarterly": _resets(days, 3)}
    windows = scoring_windows(days)
    for name, orders in schedules.items():
        require(orders.keys() == {sessions[i] for i in resets["monthly"]}
                and all(row.keys() == panel.keys() for row in orders.values()), "Changed P40 orders")
        require(accounts[name].keys() == {mode + str(f) for mode in resets for f in FEES},
                "Missing P40 cases")
        for mode, indices in resets.items():
            targets = {i: np.array([float(orders[sessions[i]][k]) for k in symbols]) for i in indices}
            for fee in FEES:
                _account(levels, targets, fee, windows, accounts[name][mode + str(fee)])


def scoring_windows(days):
    windows = {}
    for label in (FULL, *WINDOWS):
        first, last = map(int, label.split("–"))
        left = bisect_left(days, date(first, 1, 1))
        right = bisect_left(days, date(last + 1, 1, 1))
        windows[label] = left, right, (days[right-1] - days[left-1]).days
    return windows


def comparisons(group):
    """Check reported differences and strict wins using exact rational arithmetic."""
    from fractions import Fraction as F
    accounts = group["accounts"]
    for fee in map(str, FEES):
        for name, cases in accounts.items():
            monthly, quarterly = cases["monthly"+fee], cases["quarterly"+fee]
            gap = group["gaps"][name][fee]
            def delta(metric, period=FULL):
                return F(quarterly["periods"][period][metric]) - F(monthly["periods"][period][metric])
            require(F(gap["growth"]) == delta("cagr") and F(gap["relief"]) == -delta("max_drawdown")
                    and F(gap["turnover_saved"]) == -delta("turnover")
                    and F(gap["cost_saved"]) == F(monthly["cost_usd"]) - F(quarterly["cost_usd"])
                    and gap["growth_wins"] == sum(delta("cagr", p) > 0 for p in WINDOWS)
                    and gap["loss_wins"] == sum(delta("max_drawdown", p) < 0 for p in WINDOWS),
                    "Incorrect P40 frequency comparison")
            if name == "mix":
                continue
            for mode in ("monthly","quarterly"):
                case = mode + fee
                lead = group["advantages"][case][name]
                base = cases[case]["periods"][FULL]
                mix = accounts["mix"][case]["periods"][FULL]
                require(F(lead["growth"]) + F(base["cagr"]) == F(mix["cagr"])
                        and F(lead["relief"]) + F(mix["max_drawdown"]) == F(base["max_drawdown"]),
                        "Incorrect P40 benchmark comparison")
