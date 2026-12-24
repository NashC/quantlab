"""Descriptive ETF performance by calendar year and prior benchmark trend."""
from itertools import groupby
from math import fsum

from quantlab.etf_rolling import summarize
from quantlab.etf_walk import _calendar
from quantlab.historian import require


def analyze(days, wealth, benchmark):
    """Condition each daily return on the 63 intervals ending one close earlier."""
    rolling = summarize(days, wealth, benchmark)
    strategy = list(map(float, wealth))
    market = list(map(float, benchmark))
    dates = list(days)
    calendar = _calendar(int(dates[0][:4]), int(dates[-1][:4]))
    offsets = {day:i for i,day in enumerate(calendar)}
    require(all(day in offsets for day in dates), "Unexpected exchange session")
    groups = {"Up or flat": [], "Down": []}
    for i in range(64, len(dates)):
        if offsets[dates[i]]-offsets[dates[i-64]] != 64:
            continue
        label = "Up or flat" if market[i-1] >= market[i-64] else "Down"
        groups[label].append(i)

    def average(path, indices):
        if not indices:
            return None
        return fsum((path[i]-path[i-1])/path[i-1] for i in indices)/len(indices)

    regimes = [dict(label=label, sessions=len(indices), strategy=average(strategy, indices),
                    benchmark=average(market, indices)) for label, indices in groups.items()]
    expected = {year:list(rows) for year, rows in groupby(calendar, key=lambda d: d[:4])}
    years = []
    start = 0
    for year, rows in groupby(dates, key=lambda d: d[:4]):
        observed = list(rows)
        end = start + len(observed) - 1
        partial = observed != expected[year]
        if start and dates[start-1] != expected[str(int(year)-1)][-1]:
            partial = True
        # The prior year's last close carries the overnight move into January.
        # Only the initial segment uses the pre-fee account value.
        years.append(dict(year=int(year), partial=partial, start=dates[start], end=dates[end],
                          strategy=strategy[end]/(strategy[start-1] if start else 10000.)-1,
                          benchmark=market[end]/(market[start-1] if start else 10000.)-1))
        start = end + 1
    return dict(rolling=rolling, regimes=regimes, years=years)
