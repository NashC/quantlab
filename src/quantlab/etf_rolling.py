"""Rolling and drawdown diagnostics for aligned, net-of-cost ETF accounts."""
from datetime import date
from math import fsum, isfinite

from quantlab.historian import require


def summarize(days, wealth, benchmark):
    """Use actual close-to-close intervals. Initial cash is a peak, not a return row.

    Downside capture is the ratio of arithmetic mean returns on negative
    benchmark days. Ties do not count as wins. Rolling windows overlap.
    """
    require(0 < len(days) == len(wealth) == len(benchmark), "Expected aligned accounts")
    dates = [date.fromisoformat(day) for day in days]
    require(all(a < b for a,b in zip(dates, dates[1:])), "Expected ordered trading dates")
    path, market = list(map(float, wealth)), list(map(float, benchmark))
    require(all(isfinite(v) and v > 0 for series in (path, market) for v in series),
            "Expected positive finite balances")

    peak, peak_day = 10000., "initial_cash"
    longest = current = wins = 0
    start = recovery = worst = worst_end = None
    negative, portfolio = [], []
    for i, value in enumerate(path):
        if value >= peak:
            if current > longest:
                longest, start, recovery = current, peak_day, days[i]
            peak, peak_day, current = value, days[i], 0
        else:
            current += 1
        if i and market[i] < market[i-1]:
            negative.append((market[i]-market[i-1])/market[i-1])
            portfolio.append((value-path[i-1])/path[i-1])
        if i >= 252:
            change = (value-path[i-252])/path[i-252]
            wins += change > (market[i]-market[i-252])/market[i-252]
            if worst is None or change < worst:
                worst, worst_end = change, days[i]
    # Keep the first longest episode on ties. Report active duration separately.
    if current > longest:
        longest, start, recovery = current, peak_day, None
    count = max(0, len(days)-252)
    return dict(worst_252=worst, worst_252_end=worst_end, window_count=count,
                beat_rate=wins/count if count else None,
                underwater_sessions=longest, peak=start, recovery=recovery,
                unrecovered=current > 0, current_underwater_sessions=current,
                downside_capture=fsum(portfolio)/fsum(negative) if negative else None,
                down_sessions=len(negative))
