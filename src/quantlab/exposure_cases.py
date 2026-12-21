"""P57 retrospective exposure attribution with delayed monthly fills."""

from decimal import Context, Decimal as D, localcontext

from quantlab import strategy_account, strategy_walk
from quantlab.historian import require


CAP = D("0.8")
LAGS = (0, 1, 5)


def _mean(rows, symbol):
    # No exposure accrues after the final close.
    return sum(D(r["sleeves"][symbol]["weight"]) for r in rows[:-1]) / (len(rows) - 1)


def _match(rows, symbol, orders):
    """Full-sample diagnostic only. Solve for actual exposure between resets."""
    if len(set(orders.values())) == 1:
        return next(iter(orders.values()))
    desired = _mean(rows, symbol)
    relative = []
    for row in rows[:-1]:
        sleeves = row["sleeves"]
        ratio = D(sleeves[symbol]["total_index"]) / D(sleeves["BIL"]["total_index"])
        if row["date"] in orders:
            base = ratio
        relative.append(ratio / base)

    # For relative growth r since the last fill, the ETF weight is
    # w*r/(1-w+w*r), increasing in w for every positive r. Costs scale
    # account value but leave the target proportions unchanged at a fill.
    lo, hi = D(0), CAP
    for _ in range(50):
        w = (lo + hi) / 2
        odds = (1 - w) / w
        actual = sum(r / (r + odds) for r in relative) / len(relative)
        if abs(actual - desired) <= D("1e-14"):
            break
        if actual < desired:
            lo = w
        else:
            hi = w
    return w


def evaluate(panel, symbol, targets, fee, lag):
    """Keep entry fixed. Apply each later frozen target after lag exchange sessions."""
    require(type(lag) is int and lag in LAGS and fee in ("5", "15"), "Unexpected P57 delay or fee")
    require(isinstance(panel, dict) and isinstance(symbol, str) and symbol != "BIL"
            and panel.keys() == {symbol, "BIL"}, "Expected the frozen ETF and BIL")
    days = strategy_walk.sessions()
    require(all(len(rows) == len(days) and all(r["date"] == d for r, d in zip(rows, days))
                for rows in panel.values()), "Changed exposure calendar")
    fills = strategy_walk.schedule(days, "momentum")
    plan = dict(rule="momentum", lookback=252, fills=fills)
    original = {r["fill_date"]: D(r["spy_weight"]) for r in strategy_walk.decisions(panel[symbol], plan)}
    require(isinstance(targets, dict) and all(isinstance(v, D) and v.is_finite() for v in targets.values())
            and targets == original, "Changed P56 targets")
    positions = {day: i for i, day in enumerate(days)}
    delayed = {}
    for j, day in enumerate(original):
        i = positions[day] + (lag if j else 0)
        require(i < len(days) and days[i][:7] == day[:7], "Delay exceeds fill month")
        delayed[days[i]] = targets[day]

    def simulate(weights):
        return strategy_account.ledger(panel, weights, symbol=symbol, fee_bp=fee)

    with localcontext(Context(prec=50)):
        strategy = simulate(delayed)
        constant = _match(strategy, symbol, delayed)
        orders = dict(strategy=delayed, monthly=dict.fromkeys(delayed, CAP),
                      matched=dict.fromkeys(delayed, constant))
        accounts = dict(strategy=strategy, monthly=simulate(orders["monthly"]),
                        matched=simulate(orders["matched"]))
        require(abs(_mean(strategy, symbol) - _mean(accounts["matched"], symbol)) <= D("1e-10"),
                "Exposure mismatch after execution")
    return orders, accounts
