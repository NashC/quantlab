"""Execute fixed-universe ETF strategies on qualified total-return matrices."""
from datetime import date
from math import ceil

import numpy as np

from quantlab import archive_rules, rotation_dates
from quantlab.historian import require


def _fill(marked, cash, target, rate):
    """Only ETF trades incur fees. Cash is the residual after the capital allocation."""
    gross = float(marked.sum()) + cash
    net = gross
    for _ in range(12):
        net = gross - rate * float(np.abs(target * net - marked).sum())
    assets = target * net
    orders = assets - marked
    traded = float(np.abs(orders).sum())
    fee = traded * rate
    residual = max(0., net - float(assets.sum()))
    require(net > 0 and abs(float(assets.sum()) + residual + fee - gross) <= gross * 1e-12,
            "Strategy trade does not balance")
    return assets, residual, orders, fee, traded/gross


def simulate(days, symbols, returns, spec, volume, benchmark, *, window=None, adjust=None):
    """Use the prior close for entry and month-end closes for later signals."""
    opening = rotation_dates.entry(spec)
    if window is not None:
        start, end = window
        require(start in days and end in days and opening <= start < end,
                "Choose two ordered exchange sessions inside the eligible period")
        opening = start
        days = days[:days.index(end)+1]
        returns = returns[:len(days)-1]
        if volume is not None:
            volume = volume[:len(days)-1]
        if benchmark is not None:
            benchmark = benchmark[:len(days)-1]
    first = days.index(opening)
    schedule = [(first-1,first-1+spec["delay"])]
    require(schedule[0][1] < len(days)-1,"Allow an entry and a later valuation session")
    for i in range(first+1,len(days)):
        if (days[i][:7] != days[i-1][:7] and
                (spec["frequency"]=="monthly" or days[i][5:7] in ("01","04","07","10"))):
            fill = i-1+spec["delay"]
            if window is not None and (fill >= len(days) or i-1 < schedule[-1][1]):
                continue
            schedule.append((i-1,fill))
    require(schedule[-1][1] < len(days), "Fill beyond the panel")
    n = len(symbols)
    labels = ["strategy","reset","hold"]
    if spec["benchmark"]:
        require(isinstance(benchmark,np.ndarray) and benchmark.shape==(len(days)-1,)
                and np.isfinite(benchmark).all() and (benchmark > -1).all(), "Invalid benchmark")
        labels.append("benchmark")
    paths = np.full((len(labels),len(days)-first),10000.)
    assets = np.zeros((3,n))
    cash = np.full(3,10000.)
    costs = np.zeros(len(labels))
    turnover = np.zeros(len(labels))
    rate = spec["fee_bp"]/10000
    if spec["benchmark"]:
        start = schedule[0][1]
        principal = 10000/(1+rate)
        paths[3,start-first] = principal
        paths[3,start-first+1:] = principal*np.cumprod(1+benchmark[start:])
        costs[3], turnover[3] = principal*rate, principal/10000
    # Keep signed position details within the receipt size limit. Always retain
    # the first and final fills. Every fill affects the full daily account paths.
    stride = max(1, ceil(len(schedule)*min(n,2*(spec["top_n"] or n))/200000))
    details = []
    for step,(signal,fill) in enumerate(schedule):
        # Return row signal-1 ends on the signal date. No price from the delay
        # or the execution close is allowed to influence either screen.
        history = returns[signal-252:signal]
        recent = None if volume is None else volume[signal-252:signal]
        counts = {}
        eligible, picked = archive_rules.select(history,recent,spec,counts=counts)
        target, equal = np.zeros(n), np.zeros(n)
        if len(eligible):
            equal[eligible] = 1/len(eligible)
        risk = np.zeros(n)
        if len(picked):
            target[picked], risk[picked] = archive_rules.allocate(history[-spec["lookback"]:,picked],spec)
        if adjust is not None:
            target = adjust(history, target, picked, days[signal], days[fill])
        require(np.isfinite(target).all() and (target>=0).all()
                and target.max() <= spec["cap_pct"]/100 + 1e-12
                and target.sum() <= 1-spec["cash_pct"]/100 + 1e-12,
                "Portfolio exceeds the requested investment limits")
        counts.update(selected=len(picked), invested=int(np.count_nonzero(target)))
        for j, weights in enumerate((target,equal,equal)):
            if j==2 and step:
                continue
            assets[j], cash[j], orders, fee, traded = _fill(assets[j],cash[j],weights,rate)
            costs[j] += fee
            turnover[j] += traded
            if j == 0 and (step%stride==0 or step==len(schedule)-1):
                positions = [dict(symbol=symbols[k], weight=float(weights[k]), trade=float(orders[k]),
                                  risk=float(risk[k]) if np.isfinite(risk[k]) else None)
                             for k in np.flatnonzero((weights>0)|(orders!=0))]
                details.append(dict(decision=days[signal],fill=days[fill],fee=fee,turnover=traded,counts=counts,
                                    cash=float(cash[j]/(cash[j]+assets[j].sum())), positions=positions))
        paths[:3,fill-first] = assets.sum(axis=1)+cash
        end = schedule[step+1][1] if step+1<len(schedule) else len(days)-1
        if end>fill:
            factors = np.cumprod(1+returns[fill:end],axis=0)
            paths[:3,fill-first+1:end-first+1] = np.einsum("ij,tj->it",assets,factors)+cash[:,None]
            assets *= factors[-1]
    require(np.isfinite(paths).all() and paths.min()>0,"Invalid strategy path")
    elapsed = (date.fromisoformat(days[-1])-date.fromisoformat(days[first])).days
    accounts = {}
    for j,label in enumerate(labels):
        path = paths[j]
        peaks = np.maximum(10000,np.maximum.accumulate(path))
        accounts[label] = dict(ending_wealth=float(path[-1]), cagr=float((path[-1]/10000)**(365.25/elapsed)-1),
                               max_drawdown=float((1-path/peaks).max()),cost=float(costs[j]),
                               turnover=float(turnover[j]))
        require(all(np.isfinite(v) for v in accounts[label].values()),"Invalid account metrics")
    return dict(accounts=accounts, days=list(days[first:]), wealth=dict(zip(labels,paths.tolist())),
                rebalances=details,detail_stride=stride,fills=len(schedule),universe_size=n,
                retrospective=True,research_authorized=False)
