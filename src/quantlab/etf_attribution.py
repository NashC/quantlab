"""Full-period ETF and sleeve contributions in account dollars."""
from collections import defaultdict

import numpy as np

from quantlab import etf_exposures, etf_multiasset, etf_optimize
from quantlab.historian import require


def _anchor(mix, history, names, index):
    if mix["method"] in etf_optimize.METHODS:
        columns = [index[s] for s in mix["symbols"]]
        weights = np.zeros(len(names))
        weights[columns] = etf_optimize.optimize(history[:, columns], mix["method"], mix["cap"])
    else:
        weights = etf_multiasset.allocate(names, history, mix["weights"], mix["method"])
    return weights * ((100-mix["tactical_pct"])/100)


def _close(actual, expected):
    require(np.allclose(actual, expected, atol=1e-7, rtol=1e-11),
            "ETF contributions differ from the saved account")


def _relative(symbol, returns, start, fill, rate, result, report):
    """Subtract the buy-and-hold benchmark once, even if held by both accounts."""
    path = result["wealth"]["benchmark"]
    account = result["accounts"]["benchmark"]
    stop = start + len(result["days"]) - 1
    require(len(path) == len(result["days"]) and start <= fill < stop
            and returns is not None and returns.ndim == 1 and len(returns) >= stop,
            "Expected aligned benchmark returns")
    # Cash is idle through the delay. The initial charge reduces invested capital.
    principal = 10000. / (1. + rate)
    cost = principal * rate
    _close(cost, account["cost"])
    _close(path[:fill-start], 10000.)
    _close(path[fill-start], principal)
    _close(path[fill-start+1:], principal * np.cumprod(1. + returns[fill:stop]))
    _close(path[-1], account["ending_wealth"])
    net = path[-1] - 10000.
    gross_gap = report["gross"] - (net + cost)
    fee_gap = report["fees"] - cost
    net_gap = result["accounts"]["strategy"]["ending_wealth"] - path[-1]
    _close(gross_gap - fee_gap, net_gap)
    by_symbol = {r["symbol"]: r["net"] for r in report["funds"]}
    by_symbol[symbol] = by_symbol.get(symbol, 0.) - net
    _close(sum(by_symbol.values()), net_gap)
    funds = [dict(symbol=k, net=v) for k,v in by_symbol.items()]
    funds.sort(key=lambda r: (-r["net"], r["symbol"]))
    return dict(benchmark=symbol, benchmark_net=net, gross_gap=gross_gap,
                fee_gap=fee_gap, net_gap=net_gap, funds=funds)


def attribute(plan, packet, values, result, *, benchmark=None):
    """Reconstruct trades from the complete log. Cash earns zero.

    The portfolio receipt stores the combined target. Recreate the core from
    the decision history, leaving the tactical sleeve as the residual. Only
    same-direction sleeve orders share the fee on a net external trade.
    """
    rows = result["rebalances"]
    require(result["detail_stride"] == 1 and len(rows) == result["fills"],
            "Attribution requires every fill. Choose a shorter period or fewer ETFs.")
    names, days = plan["symbols"], result["days"]
    index = {s:i for i,s in enumerate(names)}
    calendar = {day:i for i,day in enumerate(packet["days"])}
    start = calendar[days[0]]
    require(values.shape == (len(calendar)-1,len(names))
            and list(packet["days"][start:start+len(days)]) == list(days),
            "ETF prices and fill dates must align")
    fills = {row["fill"]:row for row in rows}
    require(len(fills) == len(rows) and fills.keys() <= set(days), "Invalid ETF fill dates")
    mix = plan.get("portfolio")
    rate = plan["settings"]["fee_bp"]/10000
    holdings, core, profits, fees = np.zeros((4,len(names)))
    active = np.zeros(len(names),dtype=bool)
    cash = 10000.
    core_net = 0.
    for i, day in enumerate(days):
        if i:
            returns = values[start+i-1]
            profits += holdings*returns
            holdings *= 1 + returns
            if mix:
                core_net += float(core @ returns)
                core *= 1 + returns
        if day in fills:
            row = fills[day]
            orders, weights = np.zeros((2,len(names)))
            traded = [p["symbol"] for p in row["positions"]]
            require(len(set(traded)) == len(traded) and set(traded) <= index.keys(),
                    "Unknown or duplicate ETF in fill")
            for position in row["positions"]:
                j = index[position["symbol"]]
                orders[j], weights[j] = position["trade"], position["weight"]
                active[j] = True
            charges = np.abs(orders)*rate
            _close(charges.sum(),row["fee"])
            fees += charges
            cash -= float(orders.sum()+charges.sum())
            holdings += orders
            total = float(holdings.sum()) + cash
            _close(holdings,weights*total)
            if mix:
                signal = calendar[row["decision"]]
                require(252 <= signal < start+i, "Invalid portfolio decision window")
                anchor = _anchor(mix,values[signal-252:signal],names,index)
                require((anchor <= weights + 1e-12).all(), "Core exceeds the combined target")
                target = anchor*total
                # When the sleeves buy and sell the same ETF, only the residual
                # order incurs a fee. Clip core participation at that residual.
                core_traded = np.clip((target-core)*np.sign(orders),0.,np.abs(orders))
                core_net -= float(core_traded.sum())*rate
                core = target
        _close(holdings.sum()+cash,result["wealth"]["strategy"][i])

    gross, paid = float(profits.sum()), float(fees.sum())
    net = gross-paid
    account = result["accounts"]["strategy"]
    _close(paid,account["cost"])
    _close(10000.+net,account["ending_wealth"])
    items = {r["code"]:r for r in packet["instruments"]}
    assets = defaultdict(float)
    funds = []
    for j in np.flatnonzero(active):
        symbol = names[j]
        asset = etf_exposures.classify(items[symbol])["asset"]
        contribution = float(profits[j]-fees[j])
        assets[asset] += contribution
        funds.append(dict(symbol=symbol,asset=asset,gross=float(profits[j]),
                          fees=float(fees[j]),net=contribution))
    funds.sort(key=lambda r:(-r["net"],r["symbol"]))
    _close(sum(assets.values()),net)
    components = dict(core=core_net,tactical=net-core_net) if mix else dict(strategy=net)
    report = dict(funds=funds,assets=dict(assets),components=components,gross=gross,fees=paid,net=net,
                fee_policy="Fees follow each net ETF trade, shared in proportion to same-direction sleeve orders.")
    symbol = plan["settings"].get("benchmark")
    if symbol:
        require(rows, "Expected a benchmark entry date")
        if symbol in index:
            benchmark = values[:,index[symbol]]
        report["relative"] = _relative(symbol, benchmark, start, min(calendar[d] for d in fills),
                                       rate, result, report)
    return report
