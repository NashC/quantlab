"""Independently reconstruct calendar omissions and prior-close market groups."""
from datetime import date
from fractions import Fraction
from math import fsum, log1p

import numpy as np

from quantlab.historian import require
from quantlab.mix_audit import check


def verify(panel, monthly, selective, result):
    days = [row["date"] for row in monthly]
    start = next(i for i,d in enumerate(days) if d >= "2011")
    years = np.array([int(d[:4]) for d in days[start:]])
    elapsed = np.diff([date.fromisoformat(d).toordinal() for d in days[start-1:]])
    returns = np.array([[float(r["wealth_usd"]) for r in rows[start-1:]]
                        for rows in (monthly, selective)])
    increments = np.diff(np.log(returns), axis=1)
    for year in range(2011,2026):
        keep = years != year
        path = np.cumsum(increments[:, keep], axis=1)
        growth = np.expm1(path[:, -1]*365.25/elapsed[keep].sum())
        peaks = np.maximum(0, np.maximum.accumulate(path, axis=1))
        losses = -np.expm1(np.min(path-peaks, axis=1))
        row = result["years"][str(year)]
        check(row["growth"], growth[1]-growth[0])
        check(row["relief"], losses[0]-losses[1])

    buckets = {"leading":[], "lagging":[]}
    for i in range(start,len(days)):
        if days[i][:7] != days[i-1][:7]:
            def level(name, offset):
                return Fraction(panel[name][i-offset]["total_index"])
            ahead = level("TLT",1)*level("BIL",64) > level("BIL",1)*level("TLT",64)
            group = buckets["leading" if ahead else "lagging"]
            group.append((i, []))
        group[-1][1].append(log1p(float(selective[i]["net_return"])) - log1p(float(monthly[i]["net_return"])))
    for key, months in buckets.items():
        gaps = [fsum(values) for _,values in months]
        wins = 0
        for (i,values), gap in zip(months, gaps, strict=True):
            if abs(gap) > 1e-14:
                wins += int(gap > 0)
            else:
                def change(rows):
                    return Fraction(rows[i+len(values)-1]["wealth_usd"]) / Fraction(rows[i-1]["wealth_usd"])
                wins += int(change(selective) > change(monthly))
        row = result["regimes"][key]
        check(row["gap"], fsum(gaps))
        require(row["months"] == len(gaps) and wins == row["wins"], "Changed monthly counts")
