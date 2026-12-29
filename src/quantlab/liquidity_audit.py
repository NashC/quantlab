"""Recheck P44 with daily holdings and independent sorted volume windows."""
from quantlab import volume_basis
from functools import lru_cache
from decimal import Decimal as D
import numpy as np

from quantlab import mix_audit
from quantlab.historian import require


def volume(data, rows, summary):
    prices = {h["code"]:{v["session"]:v for v in h["prices"]} for h in data["histories"]}
    bases = {h["code"]:volume_basis.history_basis(h) for h in data["histories"]}
    for symbol, result in summary.items():
        ratios = []
        count = 0
        for i,row in enumerate(rows):
            if row["date"] < "2011":
                continue
            position = row["sleeves"][symbol]
            amount = abs(D(position["after_usd"]) - D(position["marked_usd"]))
            if amount < D("1e-30"):
                continue
            count += 1
            sample = [prices[symbol][r["date"]] for r in rows[i-20:i]]
            values = sorted(D(r["close_price"])*bases[symbol].shares(r["session"],r["volume"] or 0) for r in sample)
            if len(values) == 20 and values[0] > 0:
                ratios.append((amount*20000/(values[9]+values[10]),row["date"]))
        require(count == result["tickets"] and count-len(ratios) == result["missing"], "Changed volume coverage")
        if ratios:
            peak, day = max(ratios,key=lambda x:x[0])
            require(day == result["max_day"] and abs(D(result["max_bp"])/peak-1)<D("1e-18"),
                    "Changed peak order")


def crossings(panel, schedules, results):
    symbols = sorted(panel)
    days = [r["date"] for r in panel["BIL"]]
    prices = np.array([[float(r["total_index"]) for r in panel[s]] for s in symbols]).T
    start = next(i for i,d in enumerate(days) if d >= "2011")
    @lru_cache(None)
    def factor(name, fee):
        orders, selected = schedules[name]
        targets = {i:np.array([float(orders[d][k]) for k in symbols])
                   for i,d in enumerate(days) if d in selected}
        wealth = mix_audit.reconstruct(prices,targets,fee/10000,0)[0]
        return wealth[-1]/wealth[start-1]

    for name, brackets in results.items():
        def diff(fee):
            return factor("selective",fee)-factor(name,fee)
        grid = [diff(fee) for fee in (0,1,5,15,30)]
        signs = [x>0 for x in grid if abs(x)>1e-12]
        require(sum(a!=b for a,b in zip(signs,signs[1:])) == len(brackets), "Unexpected crossover count")
        for lo,hi in brackets:
            left,right = diff(float(lo)),diff(float(hi))
            require(left*right <= 0 or min(abs(left),abs(right)) < 1e-12, "Unconfirmed crossover")
