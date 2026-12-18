"""Independent P24 checks from raw terms, forecast windows and two-fund self-financing."""

from decimal import Context, Decimal as D, localcontext
from fractions import Fraction
from itertools import pairwise

from quantlab.historian import require
from quantlab.strategy_audit import _same


def _factor(old, new):
    return D(new["split"]) * (D(new["close"]) + D(new["cash"])) / D(old["close"])


def _net(asset, bills, target, rate):
    # Solve N = A + B - k (|wN - A| + |(1-w)N - B|) directly.
    # The underweight leg is traded and the other is sold, even after costs.
    direction = 1 if target * (asset + bills) >= asset else -1
    return (asset + bills + direction * rate * (asset - bills)) / (1 + direction * rate * (2*target - 1))


def _path(panel, symbol, fills, model, account, rows):
    key, extra = account["key"], account["slippage_bp"]
    rate = D(5 + int(extra)) / 10000
    predictions = model["predictions"]
    if key == "passive":
        orders = {fills[0]: D("0.8")}
    else:
        orders = {i: D(p[key + "_weight"]) for i, p in zip(fills, predictions, strict=True)}
    asset = bills = cost = turnover = exposure = drawdown = D(0)
    peak = D(10000)
    dates = panel[symbol]
    for i, row in zip(range(fills[0], len(dates)), rows, strict=True):
        entry = i == fills[0]
        if not entry:
            exposure += asset / (asset + bills)
            asset *= _factor(dates[i-1], dates[i])
            bills *= _factor(panel["BIL"][i-1], panel["BIL"][i])
        gross = D(10000) if entry else asset + bills
        if i in orders:
            w = orders[i]
            net = gross / (1 + rate) if entry else _net(asset, bills, w, rate)
            traded = abs(w * net - asset) + abs((1 - w) * net - bills)
            turnover += traded / gross
            cost += traded * rate
            asset, bills = w * net, (1 - w) * net
        else:
            net = gross
        action = "entry" if entry else "rebalance" if i in orders else "hold"
        require(row["action"] == action and row["date"] == dates[i]["date"], "Unexpected transfer trade")
        _same(row["wealth_usd"], net, "two-fund wealth")
        _same(row["sleeves"][symbol]["after_usd"], asset, "two-fund asset balance")
        peak = max(peak, net)
        drawdown = max(drawdown, 1 - net / peak)

    summary = account["summary"]
    for field, target in dict(ending_wealth_usd=net, max_drawdown=drawdown, cost_usd=cost, turnover=turnover,
                              total_return=net / 10000 - 1, mean_weight=exposure / (len(rows)-1)).items():
        _same(summary[field], target, "transfer " + field)
    return net, drawdown


def verify(panel, symbol, model, evidence, ledgers):
    """Reconstruct the P22 screen without consuming stored summary flags or engine targets."""
    dates = [r["date"] for r in panel[symbol]]
    fills = [i for i in range(1, len(dates)) if dates[i][:4] >= "2017" and dates[i-1][:7] != dates[i][:7]]
    accuracy = model["accuracy"]
    require(len(fills) == 108 and accuracy["excluded_fill_date"] == dates[fills[-1]], "Incorrect last fill")
    differences = []
    for (i, j), window in zip(pairwise(fills), accuracy["windows"], strict=True):
        require(window["fill_date"] == dates[i] and window["next_fill_date"] == dates[j]
                and window["return_count"] == j-i, "Incorrect transfer scoring window")
        # Compare the published errors by exact decimal fractions, including every year omission.
        diff = Fraction(window["ewma_abs_error"]) - Fraction(window["baseline_abs_error"])
        differences.append((dates[i][:4], diff))
    checks = dict(lower_mae=sum(v for _, v in differences) < 0,
                  lower_mae_without_each_fill_year=all(
                      sum(v for y, v in differences if y != str(year)) < 0 for year in range(2017, 2026)))
    with localcontext(Context(prec=80)):
        outcomes = {}
        for account in evidence["accounts"]:
            key = account["key"], account["slippage_bp"]
            require(key not in outcomes and account["fee_bp"] == "5", "Duplicate or mispriced transfer")
            outcomes[key] = _path(panel, symbol, fills, model, account, ledgers[key])
        require(outcomes.keys() == ledgers.keys() and len(outcomes) == 6, "Missing transfer account")
        for slip in ("0", "10"):
            old, new = outcomes["baseline", slip], outcomes["ewma", slip]
            cost = 5 + int(slip)
            checks[f"wealth_{cost}bp"] = new[0] >= old[0]
            checks[f"drawdown_{cost}bp"] = new[1] <= old[1]
    require(evidence["review"] == dict(checks=checks, all_passed=all(checks.values())),
            "Transfer screen differs from independent review")
