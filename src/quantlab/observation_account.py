"""P21 close-based simulated fills. No orders are sent or rescheduled."""

from datetime import date
from decimal import Context, Decimal, localcontext

from quantlab import observation_inputs, research_engine, strategy_account
from quantlab.calendar import xnys


def _entry(day, spy, cash, fee_bp):
    """Single observed close with no prior delivery to anchor a two-row panel."""
    rate = Decimal(fee_bp) / 10000
    invested = Decimal(cash) / (1 + rate)
    balances = {"SPY": spy * invested, "BIL": (1 - spy) * invested}
    wealth = sum(balances.values())
    return dict(date=day, action="entry", wealth_usd=str(wealth), traded_usd=str(wealth),
                cost_usd=str(wealth * rate),
                sleeves={s: dict(after_usd=str(v), weight=str(v / wealth)) for s, v in balances.items()})


def _marks(plan, days, closes, rows, targets, index, as_of_utc):
    if not days:
        return []
    first = days[0]
    cash, fee = plan["starting_cash_usd"], plan["fee_bp"]
    panel_days = days
    if len(days) == 1:
        # The P19 engine needs two consecutive sessions. Use a real warm-up
        # close if present, never tomorrow's prices or invented observations.
        start = plan["sessions"].index(first)
        if start:
            prior = plan["sessions"][start - 1]
            warmup = observation_inputs.snapshot(index, [prior], as_of_utc)["rows"]
            if prior in warmup:
                rows = {**warmup, **rows}
                panel_days = [prior, first]
    panel = observation_inputs.panel(rows, panel_days)

    def account(weights):
        if len(panel_days) == 1:
            return [_entry(first, weights[first], cash, fee)]
        return strategy_account.ledger(panel, weights, fee_bp=fee)

    benchmark = account({first: Decimal("0.8")})
    strategy = {row["date"]: row for row in account(targets)} if targets else {}
    target = None
    reconciled = ""
    marks = []
    for passive in benchmark:
        day = passive["date"]
        received = rows[day]["received_utc"]
        reconciled = max(reconciled, received)
        target = targets.get(day, target)
        entry = strategy.get(day)
        if entry is None:
            balances = dict(action="cash", wealth_usd=cash, cash_usd=cash, spy_usd="0", bil_usd="0",
                            spy_weight="0", target_spy_weight=None, drift="0", cost_usd="0", traded_usd="0")
        else:
            spy, bil = entry["sleeves"]["SPY"], entry["sleeves"]["BIL"]
            balances = dict(action=entry["action"], wealth_usd=entry["wealth_usd"], cash_usd="0",
                            spy_usd=spy["after_usd"], bil_usd=bil["after_usd"],
                            spy_weight=spy["weight"], target_spy_weight=str(target),
                            drift=str(Decimal(spy["weight"]) - target),
                            cost_usd=entry["cost_usd"], traded_usd=entry["traded_usd"])
        marks.append(dict(date=day, close_utc=closes[day], received_utc=received, reconciled_utc=reconciled,
                          benchmark_usd=passive["wealth_usd"], benchmark_cost_usd=passive["cost_usd"],
                          **balances))
    return marks


def reconcile(plan, index, decisions, as_of_utc):
    """Replay elapsed decisions against the uninterrupted first-publication history.

    Missed and paused slots leave cash or the previous holdings untouched. Drift
    is signed SPY weight less the last filled target, zero while still in cash.
    A late close can resolve a pending order only on its original fill date.
    """
    if plan["starting_cash_usd"] != "10000" or plan["fee_bp"] != "5":
        raise ValueError("Expected the frozen $10,000 account with 5 bp trading costs")
    observation_inputs.utc(as_of_utc)
    elapsed = [slot for slot in plan["slots"] if slot["cutoff_utc"] <= as_of_utc]
    if len(decisions) != len(elapsed):
        raise ValueError("Expected all elapsed decisions and no future orders")
    for slot, ticket in zip(elapsed, decisions, strict=True):
        if (any(ticket.get(k) != v for k, v in slot.items())
                or ticket["status"] not in {"ORDER", "MISSED", "PAUSED"}
                or (ticket["status"] != "ORDER" and ticket.get("spy_weight") is not None)):
            raise ValueError("Decision differs from its scheduled slot")
    first, end = plan["slots"][0]["fill_date"], plan["through"]
    calendar = xnys(date.fromisoformat(first), date.fromisoformat(end))
    closes = {d: calendar.session_close(d).isoformat() for d in plan["sessions"] if first <= d <= end}
    days = [d for d, close in closes.items() if close <= as_of_utc]
    evidence = observation_inputs.snapshot(index, days, as_of_utc)
    rows, missing = evidence["rows"], evidence["missing"]
    gap = missing[0] if missing else None
    contiguous = days[:days.index(gap)] if gap else days
    orders = [decision for decision in decisions if decision["status"] == "ORDER"]
    planned = {slot["fill_date"] for slot in plan["slots"]}
    weights = {}
    for order in orders:
        day = order["fill_date"]
        if day not in planned or day in weights:
            raise ValueError("Expected at most one simulated order per scheduled fill")
        weight = research_engine._amount(order["spy_weight"], computed=True)
        if not 0 <= weight <= Decimal("0.8"):
            raise ValueError("Invalid simulated order weight")
        weights[day] = weight
    targets = {day: weights[day] for day in contiguous if day in weights}
    with localcontext(Context(prec=50)):
        marks = _marks(plan, contiguous, closes, rows, targets, index, as_of_utc)

    by_date = {mark["date"]: mark for mark in marks}
    fills = []
    for order in orders:
        day = order["fill_date"]
        mark = by_date.get(day)
        fills.append(dict(fill_date=day, status="FILLED" if mark else "PENDING", spy_weight=order["spy_weight"],
                          blocked_by=None if mark else gap,
                          received_utc=mark["received_utc"] if mark else None,
                          reconciled_utc=mark["reconciled_utc"] if mark else None,
                          cost_usd=mark["cost_usd"] if mark else None,
                          traded_usd=mark["traded_usd"] if mark else None,
                          spy_close=rows[day]["SPY"]["close"] if mark else None,
                          bil_close=rows[day]["BIL"]["close"] if mark else None))
    return dict(fills=fills, marks=marks, missing=missing, revisions=evidence["revisions"])
