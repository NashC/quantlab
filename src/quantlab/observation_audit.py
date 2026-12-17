"""Independent checks on P21 ticket timing, economics and fill evidence."""

from datetime import datetime
from decimal import Context, Decimal as D, localcontext
from fractions import Fraction as F
from itertools import pairwise

from quantlab.calendar import NEW_YORK
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.strategy_audit import _estimate, _same


def _terms(row):
    return tuple(D(row[sym][k]) for sym in ("SPY", "BIL") for k in ("close", "cash", "split"))


def _orders(plan, deliveries, tickets):
    days = plan["sessions"]
    n = {"momentum": 252, "volatility": 63}[plan["rule"]]
    ends = [i for i in range(n, len(days) - 1) if days[i][:7] != days[i + 1][:7]]
    require(len(tickets) == len(ends) == 6 and plan["lookback"] == n, "Missing monthly opportunity")
    missed = 0
    paused = False
    orders = {}
    for i, ticket in zip(ends, tickets, strict=True):
        cutoff = ticket["cutoff_utc"]
        local = datetime.fromisoformat(cutoff).astimezone(NEW_YORK)
        require((ticket["window_start"], ticket["signal_date"], ticket["fill_date"]) ==
                (days[i - n], days[i], days[i + 1]) and local.isoformat()[:19] == days[i + 1] + "T08:00:00"
                and cutoff < plan["review_utc"], "Incorrect decision window or cutoff")
        visible = sorted((r for r in deliveries if r["date"] <= days[i] and r["received_utc"] <= cutoff),
                         key=lambda r: (r["date"], r["received_utc"]))
        first = {}
        changed = set()
        for row in visible:
            prior = first.setdefault(row["date"], row)
            if prior is not row and _terms(prior) != _terms(row):
                changed.add(row["date"])
        gaps = sorted(set(days[:i + 1]) - first.keys())
        require(ticket["missing"] == gaps and ticket["revisions"] == sorted(changed)
                and ticket["evidence_sha256"] == digest(json_bytes(visible)), "Incorrect cutoff evidence")
        paused = paused or bool(changed) or missed >= 2
        status = "PAUSED" if paused else "MISSED" if gaps else "ORDER"
        require(ticket["status"] == status, "Incorrect hold or pause decision")
        if status != "ORDER":
            missed += 1
            require(ticket["spy_weight"] is None and ticket["statistic"] is None, "Unexpected target on hold")
            continue
        missed = 0
        # Exact raw cash/split factors bypass the compounded signal index.
        window = [first[d]["SPY"] for d in days[i - n:i + 1]]
        factors = [F(b["split"]) * (F(b["close"]) + F(b["cash"])) / F(a["close"])
                   for a, b in pairwise(window)]
        statistic, weight = _estimate(plan["rule"], factors)
        _same(ticket["statistic"], statistic, "raw signal")
        require(D(ticket["spy_weight"]) == weight, "Incorrect raw signal target")
        orders[days[i + 1]] = weight
    return orders


def verify(plan, deliveries, tickets, account):
    with localcontext(Context(prec=70)):
        orders = _orders(plan, deliveries, tickets)
        earliest = {}
        for row in sorted(deliveries, key=lambda r: r["received_utc"]):
            if row["received_utc"] <= plan["review_utc"]:
                earliest.setdefault(row["date"], row)
        days = plan["sessions"]
        elapsed = days[days.index(plan["slots"][0]["fill_date"]):]
        gaps = [d for d in elapsed if d not in earliest]
        contiguous = elapsed[:elapsed.index(gaps[0])] if gaps else elapsed
        marks = account["marks"]
        require(account["missing"] == gaps and [r["date"] for r in marks] == contiguous,
                "Ledger crossed a gap or omitted a close")
        require([f["fill_date"] for f in account["fills"]] == list(orders), "Unmatched paper orders")
        fills = {f["fill_date"]: f for f in account["fills"]}
        target, latest = None, ""
        for mark in marks:
            day = mark["date"]
            row = earliest[day]
            latest = max(latest, row["received_utc"])
            require(mark["received_utc"] == row["received_utc"] and mark["reconciled_utc"] == latest,
                    "Incorrect first receipt or reconciliation time")
            if day in orders:
                fill = fills[day]
                require(mark["action"] == ("entry" if target is None else "rebalance")
                        and fill["status"] == "FILLED" and fill["blocked_by"] is None
                        and fill["spy_close"] == row["SPY"]["close"] and fill["bil_close"] == row["BIL"]["close"]
                        and all(fill[k] == mark[k] for k in ("received_utc", "reconciled_utc", "cost_usd", "traded_usd")),
                        "Fill differs from first publication or ledger")
                target = orders[day]
                _same(mark["spy_weight"], target, "filled exposure")
            else:
                require(mark["action"] == ("cash" if target is None else "hold") and not D(mark["traded_usd"]),
                        "Trade without an order")
            _same(mark["cost_usd"], D(mark["traded_usd"]) / 2000, "5 bp fee")
            cash = D(10000) if target is None else D(0)
            _same(mark["cash_usd"], cash, "cash")
            wealth = cash + D(mark["spy_usd"]) + D(mark["bil_usd"])
            _same(mark["wealth_usd"], wealth, "balances")
            _same(mark["spy_weight"], D(mark["spy_usd"]) / wealth, "SPY weight")
            _same(mark["drift"], D(mark["spy_weight"]) - (target or D(0)), "drift")
        for day in orders.keys() - set(contiguous):
            fill = fills[day]
            require(fill["status"] == "PENDING" and fill["blocked_by"] == gaps[0]
                    and all(fill[k] is None for k in ("spy_close", "bil_close", "received_utc", "reconciled_utc",
                                                      "cost_usd", "traded_usd")), "Fabricated pending fill")
