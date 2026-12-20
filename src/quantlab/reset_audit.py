"""Reconstruct each omission separately, using the independent bisection solver."""
from datetime import date
from decimal import Decimal as D, localcontext

import numpy as np

from quantlab import history_accounts, mix_audit
from quantlab.general_gaps import FULL
from quantlab.historian import require
from quantlab.strategy_audit import _same


def verify(panel, orders, selected, lag, results):
    days = history_accounts.sessions()
    start = next(i for i,d in enumerate(days) if d >= "2011")
    years = (date.fromisoformat(days[-1])-date.fromisoformat(days[start-1])).days / 365.25
    symbols = ["BIL", *sorted(set(panel)-{"BIL"})]
    levels = np.array([[float(r["total_index"]) for r in panel[s]] for s in symbols]).T
    positions = {d:i for i,d in enumerate(days) if d in selected}
    targets = {i:np.array([float(orders[d][s]) for s in symbols]) for d,i in positions.items()}
    require(results.keys() == {d for d in selected if d >= "2011"}, "Incomplete omission audit")
    for day, row in results.items():
        keep = targets.copy()
        del keep[positions[day]]
        wealth = mix_audit.reconstruct(levels, keep, .0005, lag)[0][start-1:]
        growth = np.expm1(np.log(wealth[-1]/wealth[0])/years)
        loss = np.max(1-wealth/np.maximum.accumulate(wealth))
        require(abs(float(row["cagr"])-growth) < 1e-11 and
                abs(float(row["max_drawdown"])-loss) < 1e-11, "Omission path mismatch")


def attribution(baseline, episode):
    with localcontext(prec=90):
        a = episode["attribution"]
        def factor(account):
            return 1+D(account["periods"][FULL]["total_return"])
        expected = (factor(baseline)/factor(episode["account"])).ln()*10000
        _same(a["net_log_bp"], expected, "episode relative growth")
        _same(sum(map(D, a["monthly"].values())), expected, "episode monthly sum")
        _same(D(a["gross_log_bp"])+D(a["cost_log_bp"]), expected, "episode cost split")
