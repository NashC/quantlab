"""Continuous discovery account for the two-year training grid."""
from datetime import date

import numpy as np

from quantlab import archive_strategy, etf_builder, etf_grid, etf_walk
from quantlab.historian import require


def _targets(plan, packet, values, volume, benchmark, folds):
    """Capture every target before position logs can be sampled by the Lab."""
    days, names = packet["days"], plan["symbols"]
    positions = {day:i for i,day in enumerate(days)}
    orders = []
    prior = None
    for fold in folds:
        start, end = fold["test_start"], fold["test_end"]
        year = fold["year"]
        require(2011 <= year <= 2020, "Outside discovery years")
        calendar = etf_walk._calendar(year-2, year)
        first = next(d for d in calendar if d.startswith(str(year)))
        require(plan["start"] <= fold["train_start"] == calendar[0]
                and fold["train_end"] == calendar[calendar.index(first)-1]
                and start == first and end == calendar[-1] <= plan["end"]
                and days[positions[calendar[0]]:positions[end]+1] == list(calendar)
                and (prior is None or positions[start] == prior[0]+1), "Invalid training or test dates")
        trials = fold["candidates"]
        require([(t["lookback"],t["frequency"]) for t in trials] == list(etf_grid.CASES)
                and all(0 < t["wealth"] < float("inf") for t in trials)
                and fold["winner"] == max(trials,key=lambda t:t["wealth"]), "Invalid grid winner")
        best = fold["winner"]
        rule = best["lookback"],best["frequency"]
        settings = dict(plan["settings"],lookback=rule[0],frequency=rule[1])
        changed = prior is not None and prior[1] != rule
        initial = len(orders)

        def simulate(spec, adjust=None):
            def capture(history,target,picked,decision,fill):
                if adjust is not None:
                    target = adjust(history,target,picked,decision,fill)
                signal = positions[decision]
                minimum = spec["min_dollar_volume"]
                liquid = (np.flatnonzero(volume[signal-63:signal].mean(axis=0,dtype=np.float64)>=minimum)
                          if minimum else np.arange(len(names)))
                equal = np.zeros(len(names))
                if len(liquid):
                    equal[liquid] = 1/len(liquid)
                orders.append((signal,positions[fill],target,equal,changed and len(orders)==initial))
                return target
            return archive_strategy.simulate(days,names,values,spec,volume,benchmark,
                                             window=(start,end),adjust=capture)
        if "builder" in plan:
            etf_builder.run(dict(plan,settings=settings,start=start,end=end),simulate,packet)
        else:
            simulate(settings)
        prior = positions[end],rule
    return orders


def run(plan, packet, values, volume, benchmark, folds):
    """Rebalance from drifted positions. No liquidation or cash reset at year-end."""
    require(folds and plan["end"] <= "2020-12-31" and not {"trial","portfolio","risk"}.intersection(plan),
            "Use discovery folds through 2020 and a standard or custom strategy")
    days = packet["days"]
    first, last = days.index(folds[0]["test_start"]),days.index(folds[-1]["test_end"])
    orders = _targets(plan,packet,values,volume,benchmark,folds)
    require(orders and all(s < f <= last and f-s == plan["settings"]["delay"]
                           for s,f,*_ in orders) and all(a[1] <= b[0] for a,b in zip(orders,orders[1:])),
            "Overlapping signals or invalid fill delay")
    rate = plan["settings"]["fee_bp"]/10000
    labels = ["strategy","reset","hold"]
    assets = np.zeros((3,len(plan["symbols"])))
    cash = np.full(3,10000.)
    costs,turnover = np.zeros((2,4))
    paths = np.full((4,last-first+1),10000.)
    if plan["settings"]["benchmark"]:
        labels.append("benchmark")
        opening = orders[0][1]
        principal = 10000/(1+rate)
        paths[3,opening-first] = principal
        paths[3,opening-first+1:] = principal*np.cumprod(1+benchmark[opening:last])
        costs[3],turnover[3] = principal*rate,principal/10000
    fills = []
    for step,(signal,fill,target,equal,changed) in enumerate(orders):
        for j,w in enumerate((target,equal,equal)):
            if j==2 and step:
                continue
            assets[j],cash[j],_,fee,traded = archive_strategy._fill(assets[j],cash[j],w,rate)
            costs[j] += fee
            turnover[j] += traded
            if j==0:
                fills.append(dict(decision=days[signal],fill=days[fill],fee=fee,
                                  turnover=traded,switched=changed))
        paths[:3,fill-first] = assets.sum(axis=1)+cash
        end = orders[step+1][1] if step+1<len(orders) else last
        if end>fill:
            drift = np.cumprod(1+values[fill:end],axis=0)
            paths[:3,fill-first+1:end-first+1] = np.einsum("ij,tj->it",assets,drift)+cash[:,None]
            assets *= drift[-1]
    require(np.isfinite(paths).all() and paths.min()>0,"Invalid switching account")
    elapsed = (date.fromisoformat(days[last])-date.fromisoformat(days[first])).days
    accounts = {}
    for j,label in enumerate(labels):
        p = paths[j]
        accounts[label] = dict(ending_wealth=float(p[-1]),cagr=float((p[-1]/10000)**(365.25/elapsed)-1),
            max_drawdown=float((1-p/np.maximum(10000,np.maximum.accumulate(p))).max()),
            cost=float(costs[j]),turnover=float(turnover[j]))
    transitions = [f for f in fills if f["switched"]]
    return dict(days=list(days[first:last+1]),wealth=dict(zip(labels,paths.tolist())),accounts=accounts,
                switches=len(transitions),switch_fill_fees=sum(f["fee"] for f in transitions),
                rebalances=fills,fills=len(fills),retrospective=True,research_authorized=False)
