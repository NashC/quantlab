"""P52.1 Equal allocations targeting the downside risk of P51 above bills."""
from decimal import Context, Decimal as D, ROUND_HALF_EVEN, localcontext

from quantlab import history_accounts, lag_execution, matched_bills
from quantlab.historian import require
from quantlab.research_engine import _amount

WINDOW = 126
CAP = D(".8")


def _returns(rows, days):
    require(isinstance(rows, list) and len(rows) == len(days) and all(
        isinstance(row, dict) and row.get("date") == day for row, day in zip(rows, days)
    ), "Invalid downside match calendar")
    require(rows[0].get("total_return") is None, "Unexpected opening return")
    values = [D(0), *(_amount(row.get("total_return"), computed=True) for row in rows[1:])]
    require(min(values) > -1, "Invalid downside match return")
    return values


def _estimate(excess, row, i):
    """Use static weights on each prior day's excess returns, before taking losses."""
    if i <= WINDOW:
        return 1 - CAP, dict(state="warmup", target="0", unit="0")
    n = len(excess)
    weighted = pooled = D(0)
    for j in range(i - WINDOW, i):
        daily = sum(row[k] * series[j] for k, series in excess.items())
        weighted += min(D(0), daily) ** 2
        pooled += min(D(0), sum(series[j] for series in excess.values())) ** 2
    target = (weighted / WINDOW).sqrt()
    unit = (pooled / WINDOW).sqrt() / n
    # Compare before division so a match exactly at the cap is attainable.
    if not weighted:
        state, exposure = "zero", D(0)
    elif weighted * n**2 > CAP**2 * pooled:
        state, exposure = "capped", CAP
    else:
        state, exposure = "matched", target / unit
    reserve = (1 - exposure).quantize(D("1e-24"), rounding=ROUND_HALF_EVEN)
    return reserve, dict(state=state, target=str(target), unit=str(unit))


def build(panel, orders):
    """Match P51 using the preceding 126 returns and a minimum 20% bill reserve."""
    fills, symbols = matched_bills.validate(orders)
    require(isinstance(panel, dict) and panel.keys() in (lag_execution.BONDS, lag_execution.GLOBAL)
            and panel.keys() == orders[fills[0]].keys(), "Unexpected downside match basket")
    require(all(row["BIL"] == D(".2") for row in orders.values()), "Expected P51 bill target")
    days = history_accounts.sessions()
    indices = {day: i for i, day in enumerate(days)}
    matched, stats = {}, {}
    with localcontext(Context(prec=120)):
        bills = _returns(panel["BIL"], days)
        excess = {k: [r - b for r, b in zip(_returns(panel[k], days), bills, strict=True)]
                  for k in symbols}
        for day in fills:
            reserve, stats[day] = _estimate(excess, orders[day], indices[day])
            matched[day] = matched_bills.allocate(symbols, reserve)
    return matched, stats
