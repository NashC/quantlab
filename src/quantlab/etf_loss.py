"""Reconcile the frozen momentum strategy's deepest drawdown from signed trades."""
from collections import defaultdict

import numpy as np

from quantlab import archive_strategy, etf_downside
from quantlab.codec import json_bytes
from quantlab.historian import require


def episode(marks):
    """Use the last high before the first deepest trough, including initial capital."""
    path = np.r_[10000., marks]
    peaks = np.maximum.accumulate(path)
    low = int(np.argmax(1-path/peaks))
    high = int(np.flatnonzero(path[:low+1] == peaks[low])[-1])
    recovery = np.flatnonzero(path[low+1:] >= peaks[low])
    return high, low, low+1+int(recovery[0]) if low > high and recovery.size else None


def group(item):
    if item.get("classification_review") != "issuer_review":
        return "other or unreviewed"
    if item["direction"] == "inverse":
        return "inverse including leveraged inverse"
    if item["direction"] == "long" and item["leverage"] in ("amplified", "unit"):
        return item["leverage"]+" long"
    return "other or unreviewed"


def attribute(names, returns, base, rate, metadata):
    days = base["days"]
    path = np.r_[10000., base["wealth"]["strategy"]]
    high, low, recovery = episode(path[1:])
    index = {s:i for i,s in enumerate(names)}
    fills = {row["fill"]:row for row in base["rebalances"]}
    require(len(fills) == base["fills"] and set(fills) <= set(days)
            and returns.shape == (len(days)-1, len(names)), "Incomplete trade history")
    holdings = np.zeros(len(names))
    cash = 10000.
    profits = np.zeros_like(holdings)
    fees = np.zeros_like(holdings)
    monthly = defaultdict(lambda: np.zeros_like(holdings))
    for i, day in enumerate(days, 1):
        # Old holdings earn the fill day's return. New trades occur at the close.
        gain = holdings*returns[i-2] if i > 1 else np.zeros_like(holdings)
        holdings += gain
        charges = np.zeros_like(holdings)
        if day in fills:
            row = fills[day]
            for position in row["positions"]:
                j = index[position["symbol"]]
                trade = position["trade"]
                holdings[j] += trade
                charges[j] += abs(trade)*rate
                cash -= trade
            require(abs(charges.sum()-row["fee"]) < 1e-8, "Trade fees differ")
            cash -= charges.sum()
        require(abs(holdings.sum()+cash-path[i]) < 1e-7 and holdings.min() >= -1e-7
                and cash >= -1e-7, "Daily ledger differs")
        if high < i <= low:
            profits += gain
            fees += charges
            monthly[day[:7]] += gain-charges
    net = profits-fees
    require(abs(net.sum()-(path[low]-path[high])) < 1e-7, "Unexplained drawdown")
    groups = defaultdict(float)
    funds = []
    for j in np.argsort(net, kind="stable"):
        if abs(profits[j])+fees[j] < 1e-8:
            continue
        label = group(metadata[names[j]])
        groups[label] += float(net[j])
        funds.append(dict(symbol=names[j], group=label, gross=float(profits[j]),
                          fees=float(fees[j]), net=float(net[j]), points=float(100*net[j]/path[high])))
    return dict(peak=days[high-1] if high else "initial capital", peak_value=float(path[high]),
                trough=days[low-1] if low else None, trough_value=float(path[low]),
                recovered=days[recovery-1] if recovery else None, sessions=low-high,
                gross=float(profits.sum()), fees=float(fees.sum()), net=float(net.sum()),
                drawdown=float(1-path[low]/path[high]), groups=dict(groups),
                months={month:float(row.sum()) for month,row in monthly.items()},
                monthly_funds={month:{names[j]:float(row[j]) for j in np.flatnonzero(abs(row)>1e-10)}
                               for month,row in monthly.items()}, funds=funds)


def sensitivity(plan, packet, returns, base):
    """Retrospective exclusion only. Keep the same ranking, dates and SPY series."""
    names = plan["symbols"]
    labels = {r["code"]:group(r) for r in packet["instruments"] if r["code"] in names}
    rows = []
    for excluded in (["amplified long"], ["inverse including leveraged inverse"],
                     ["amplified long", "inverse including leveraged inverse"]):
        keep = [i for i,s in enumerate(names) if labels[s] not in excluded]
        variant = archive_strategy.simulate(
            packet["days"], [names[i] for i in keep], returns[:,keep], plan["settings"],
            None, returns[:,names.index("SPY")], window=(plan["start"],plan["end"]))
        require(variant["days"] == base["days"] and
                variant["wealth"]["benchmark"] == base["wealth"]["benchmark"],
                "Mismatched sensitivity benchmark")
        rows.append(dict(excluded=excluded, remaining=len(keep),
                         **variant["accounts"]["strategy"]))
    return rows


def report(root):
    plan, packet, returns, base = etf_downside.replay(root)
    start = packet["days"].index(plan["start"])
    result = attribute(plan["symbols"], returns[start:start+len(base["days"])-1], base,
                       plan["settings"]["fee_bp"]/10000,
                       {r["code"]:r for r in packet["instruments"]})
    return dict(receipt=etf_downside.RECEIPT, matrix=plan["matrix"], retrospective=True,
                research_authorized=False, sensitivity=sensitivity(plan,packet,returns,base), **result)


if __name__ == "__main__":
    print(json_bytes(report(etf_downside.explore_studio.DEFAULT_ROOT)).decode(), end="")
