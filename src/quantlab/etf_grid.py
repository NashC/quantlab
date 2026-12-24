"""Descriptive stability across the fixed ETF Lab sensitivity grid."""
from math import isfinite
from statistics import median

from quantlab.historian import require


CASES = tuple((width, schedule) for width in (63, 126, 252)
              for schedule in ("monthly", "quarterly"))


def _metric(account, field):
    value = account.get(field) if type(account) is dict else None
    require(type(value) in (float, int) and isfinite(value), "Invalid batch account metric")
    return value


def summarize(rows):
    """Count strict wins against each run's matching reset account.

    Missing or unsuccessful cases suppress all aggregate performance. The six
    runs share history and their win count is descriptive, not a probability.
    """
    seen = set()
    rates, losses = [], []
    wins = 0
    for row in rows:
        case = row.get("lookback"), row.get("frequency")
        require(type(case[0]) is int and case in CASES and case not in seen,
                "Unexpected or repeated ETF batch case")
        seen.add(case)
        if "error" in row:
            require("account" not in row and "baseline" not in row, "Conflicting ETF batch result")
            continue
        strategy = row.get("account")
        end = _metric(strategy, "ending_wealth")
        benchmark = _metric(row.get("baseline"), "ending_wealth")
        rate = _metric(strategy, "cagr")
        loss = _metric(strategy, "max_drawdown")
        require(min(end, benchmark) >= 0 and rate >= -1 and 0 <= loss <= 1,
                "Invalid ETF batch performance")
        wins += end > benchmark
        rates.append(rate)
        losses.append(loss)
    complete = len(rates) == len(CASES)
    return dict(complete=complete, count=len(rates), wins=wins if complete else None,
                worst_drawdown=max(losses) if complete else None,
                median_cagr=median(rates) if complete else None,
                min_cagr=min(rates) if complete else None, max_cagr=max(rates) if complete else None)
