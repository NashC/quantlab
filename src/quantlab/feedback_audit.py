"""P48.2 Verify reset decisions against the prior close and the actual fill ledger."""

from decimal import Context, Decimal as D, localcontext
from fractions import Fraction as F

from quantlab import history_accounts
from quantlab.historian import require
from quantlab.portfolio import ordered_weights
from quantlab.research_engine import _ledger_number
from quantlab.strategy_audit import _same


def _weights(row, panel):
    sleeves = row["sleeves"]
    require(sleeves.keys() == panel.keys(), "Changed feedback sleeves")
    wealth = _ledger_number(row, "wealth_usd")
    require(wealth > 0, "Invalid feedback balance")
    result = {}
    for k, sleeve in sleeves.items():
        result[k] = _ledger_number(sleeve, "after_usd") / wealth
        _same(_ledger_number(sleeve, "weight"), result[k], "ledger weight")
    _same(sum(result.values()), D(1), "total weight")
    return result


def verify(panel, orders, selected, lag, rows):
    """Measure positive purchases from actual holdings. Resolve ties exactly."""
    require(type(lag) is int and lag in (0, 1, 5), "Invalid feedback delay")
    days = history_accounts.sessions()
    require([r["date"] for r in rows] == days and "BIL" in panel and
            all([r["date"] for r in series] == days for series in panel.values()),
            "Changed feedback dates")
    first = {day:i for i,day in enumerate(days) if not i or day[:7] != days[i-1][:7]}
    require(first.keys() == orders.keys() and isinstance(selected, (set, frozenset))
            and days[0] in selected and selected <= first.keys(), "Invalid feedback schedule")
    fills = set()
    with localcontext(Context(prec=90)):
        for day, i in first.items():
            target = orders[day]
            require(target.keys() == panel.keys(), "Incomplete feedback target")
            ordered_weights(target)
            if i:
                held = _weights(rows[i-1], panel)
                buys = sum(max(D(0), target[k] - held[k]) for k in panel)
                # Reconstruct all sleeves from the last fill, even where a corrupt
                # holding would leave the yes/no decision unchanged.
                require(last_fill < i, "Overlapping feedback decisions")
                amounts = {k:F(last_target[k]) * F(series[i-1]["total_index"]) /
                           F(series[last_fill]["total_index"]) for k,series in panel.items()}
                total = sum(amounts.values())
                require(total > 0, "Invalid feedback balance")
                drifted = {k:value/total for k,value in amounts.items()}
                for k, weight in drifted.items():
                    _same(held[k], D(weight.numerator)/D(weight.denominator), "prior holding")
                exact = sum(max(0, F(target[k])-drifted[k]) for k in panel)
                _same(buys, D(exact.numerator)/D(exact.denominator), "feedback purchases")
                trade = exact >= F(1,5)
                require(trade == (day in selected), "Wrong feedback decision")
                if not trade:
                    continue
            last_fill = i+lag if i else 0
            require(last_fill < len(days) and days[last_fill][:7] == day[:7], "Invalid fill month")
            fills.add(last_fill)
            last_target = target
            weights = _weights(rows[last_fill], panel)
            for k in panel:
                _same(weights[k], target[k], "delayed target")
    for i,row in enumerate(rows):
        expected = "entry" if not i else "rebalance" if i in fills else "hold"
        require(row["action"] == expected, "Wrong feedback fill date")
