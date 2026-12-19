"""Independent P35 checks using balance ratios and a fixed-point fee calculation."""

from datetime import date
from math import isclose

import numpy as np

from quantlab.historian import require


def check(a, b):
    require(isclose(float(a),float(b),rel_tol=1e-10,abs_tol=1e-10), "P35 independent mismatch")


def periods(rows, report):
    dates = [r["date"] for r in rows]
    for label, summary in report.items():
        start, end = label.split("–")
        first, stop = dates.index(next(d for d in dates if d.startswith(start))), sum(d[:4] <= end for d in dates)
        segment = rows[first:stop]
        path = np.cumprod([1., *(1+float(r["net_return"]) for r in segment)])
        years = (date.fromisoformat(dates[stop-1])-date.fromisoformat(dates[first-1])).days/365.25
        check(summary["total_return"], path[-1]-1)
        check(summary["cagr"], path[-1]**(1/years)-1)
        check(summary["max_drawdown"], 1-min(path/np.maximum.accumulate(path)))
        check(summary["turnover"], sum(float(r["traded_usd"])/float(r["wealth_before_costs_usd"]) for r in segment))


def verify(panel, schedules, balances, choices, rows, case):
    symbols = sorted(panel)
    winners = {}
    for decision in choices:
        year = decision["year"]
        gains = {name: marks[year-1]/marks.get(year-4,10000.)-1 for name,marks in balances.items()}
        for name, value in gains.items():
            check(decision["scores"][name], value)
        winners[year] = decision["winner"]
        check(gains[winners[year]], max(gains.values()))
    levels = np.array([[float(r["total_index"]) for r in panel[s]] for s in symbols]).T
    holdings = np.zeros(len(symbols))
    rate = .0015 if case == "cost15" else .0005
    for i,row in enumerate(rows):
        if i:
            holdings *= levels[i]/levels[i-1]
        gross = holdings.sum() if i else 10000.
        j = i-1 if case == "delay" and i else i
        day = rows[j]["date"]
        fee = 0.
        if not i or (j and day[:7] != rows[j-1]["date"][:7]):
            target = schedules[winners.get(int(day[:4]),"blend")][day]
            w = np.array([float(target[s]) for s in symbols])
            for _ in range(10):
                fee = rate * np.abs((gross-fee)*w-holdings).sum()
            holdings = w*(gross-fee)
        check(row["cost_usd"], fee)
        check(row["wealth_usd"], holdings.sum())
