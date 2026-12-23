"""Signal-close trend and absolute momentum screens for ETF comparisons."""
import numpy as np

from quantlab.archive_rules import _returns
from quantlab.historian import require


RULES = ("none", "trend", "absolute", "both")
PERIODS = (50, 100, 200, 252)


def eligible(history, rule, period):
    """Screen columns of 252 daily simple returns through the decision close.

    Trend uses the last N closes (N-1 returns), absolute momentum the last
    N returns. Match archive_rules' 12-decimal log comparison for ties.
    """
    require(type(rule) is str and rule in RULES, "Invalid ETF signal rule")
    require(type(period) is int and period in PERIODS, "Invalid ETF signal period")
    history = _returns(history, 252)
    passed = np.ones(history.shape[1], dtype=bool)
    if rule == "none":
        return passed
    logs = np.log1p(history[-period:])
    if rule in ("absolute", "both"):
        passed &= logs.sum(axis=0).round(12) > 0
    if rule in ("trend", "both"):
        # Rebase the first close to 1 and include it in the arithmetic mean.
        levels = logs[1:].cumsum(axis=0)
        with np.errstate(under="ignore"):
            average = np.logaddexp.reduce(levels, axis=0, initial=0.) - np.log(period)
        passed &= (levels[-1] - average).round(12) > 0
    return passed
