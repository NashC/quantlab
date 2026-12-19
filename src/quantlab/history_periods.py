"""P29.4 fixed subperiods and years on continuously held P28 allocations."""

from bisect import bisect_left
from datetime import date
from decimal import Context, Decimal as D, localcontext
from math import prod

from quantlab import equity_mix, explore
from quantlab.historian import require
from quantlab.research_engine import _ledger_number
from quantlab.strategy_audit import _same


def _period(name, first, stop, days, marks, factors, costs):
    # marks[0] is starting cash. At later boundaries marks[first] is the previous close.
    peak = marks[first]
    loss = linked_loss = D(0)
    relative = D(1)
    for i in range(first, stop):
        peak = max(peak, marks[i + 1])
        loss = max(loss, 1 - marks[i + 1] / peak)
        # Independently roll wealth relative to its running peak using net returns alone.
        relative = min(D(1), relative * factors[i])
        linked_loss = max(linked_loss, 1 - relative)
    growth = marks[stop] / marks[first]
    _same(growth, prod(factors[first:stop]), "P29 period growth")
    _same(loss, linked_loss, "P29 period drawdown")
    return dict(name=name, start=days[first], through=days[stop - 1], total_return=str(growth - 1),
                max_drawdown=str(loss), cost_usd=str(sum(costs[first:stop])))


def _link(parts, growth, cost):
    _same(prod(1 + D(p["total_return"]) for p in parts), growth, "P29 linked growth")
    _same(sum(D(p["cost_usd"]) for p in parts), cost, "P29 linked costs")


def _account(rows, days, bounds):
    require(isinstance(rows, list) and len(rows) == len(days), "Incomplete P29 ledger")
    marks, factors, costs = [D(10000)], [], []
    for row, day in zip(rows, days, strict=True):
        require(isinstance(row, dict) and row.get("date") == day, "Unmatched P29 session")
        net = _ledger_number(row, "wealth_usd")
        factor = 1 + _ledger_number(row, "net_return")
        cost = _ledger_number(row, "cost_usd")
        require(net > 0 and factor > 0, "Invalid P29 balance")
        _same(net, marks[-1] * factor, "P29 daily balance")
        _same(net + cost, _ledger_number(row, "wealth_before_costs_usd"), "P29 daily cost")
        marks.append(net)
        factors.append(factor)
        costs.append(cost)

    def interval(first, last):
        name = str(first) if first == last else f"{first}–{last}"
        return _period(name, bounds[first], bounds[last + 1], days, marks, factors, costs)

    years = [interval(y, y) for y in range(2008, 2026)]
    periods = [interval(2008, 2019), interval(2020, 2025)]
    for span, parts in zip(periods, (years[:12], years[12:]), strict=True):
        _link(parts, 1 + D(span["total_return"]), D(span["cost_usd"]))
    _link(periods, marks[-1] / marks[0], sum(costs))
    return periods + years


def audit_summary(account, periods):
    """Compare independently aggregated annual, stress and whole-account evidence."""
    years = {p["name"]: p for p in periods[2:]}
    with localcontext(Context(prec=80)):
        _link(list(years.values()), 1 + D(account["total_return"]), D(account["cost_usd"]))
        for event in account["stress"]:
            if event["name"] in years:
                year = years[event["name"]]
                require((event["start"], event["through"]) == (year["start"], year["through"]),
                        "Mismatched annual stress dates")
                for field in ("total_return", "max_drawdown"):
                    _same(event[field], D(year[field]), "annual stress " + field)


def evaluate(ledgers, days):
    """Keep positions across the 2020 boundary, resetting only the local drawdown peak."""
    require(days == explore.sessions_for(date(2008, 1, 2), date(2025, 12, 31)), "Unexpected P29 calendar")
    keys = equity_mix.targets().keys()
    require(isinstance(ledgers, dict) and ledgers.keys() == keys, "Expected twelve P29 accounts")
    return measure(ledgers, days)


def measure(ledgers, days):
    """Evaluate all P29 periods on a previously validated XNYS panel."""
    bounds = {y: bisect_left(days, str(y)) for y in range(2008, 2027)}
    with localcontext(Context(prec=80)):
        return {k: _account(ledgers[k], days, bounds) for k in ledgers}
