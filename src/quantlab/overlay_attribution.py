"""Additive attribution of 2011–2025 gains, normalized by the last 2010 close."""

from bisect import bisect_left
from decimal import Context, Decimal as D, localcontext

from quantlab import history_accounts
from quantlab.historian import require
from quantlab.research_engine import _ledger_number
from quantlab.strategy_audit import _same


def evaluate(rows):
    """Reconcile net gain by holding and by actual reset versus hold closes."""
    days = history_accounts.sessions()
    require(isinstance(rows, list) and len(rows) == len(days)
            and all(isinstance(r, dict) and r.get("date") == d for r, d in zip(rows, days)),
            "Expected complete P37 ledger")
    first = bisect_left(days, "2011")
    opening = rows[first-1]
    sleeves = opening.get("sleeves")
    initial = _ledger_number(opening, "wealth_usd")
    require(initial > 0 and isinstance(sleeves, dict) and sleeves, "Invalid opening account")
    with localcontext(Context(prec=80)):
        previous = initial
        balances = {k: _ledger_number(s, "after_usd") for k, s in sleeves.items()}
        _same(sum(balances.values()), initial, "opening holdings")
        gains = dict.fromkeys(sorted(balances), D(0))
        costs = reset = hold = D(0)
        for row in rows[first:]:
            sleeves = row.get("sleeves")
            action = row.get("action")
            require(isinstance(sleeves, dict) and sleeves.keys() == gains.keys()
                    and action in ("hold", "rebalance"), "Invalid P37 holdings or action")
            wealth = _ledger_number(row, "wealth_usd")
            fee = _ledger_number(row, "cost_usd")
            require(wealth > 0 and fee >= 0 and (action == "rebalance" or not fee), "Invalid balance or fee")
            marked = D(0)
            for symbol, sleeve in sleeves.items():
                require(isinstance(sleeve, dict), "Invalid sleeve")
                before = _ledger_number(sleeve, "marked_usd")
                after = _ledger_number(sleeve, "after_usd")
                trade = _ledger_number(sleeve, "trade_usd")
                require(action == "rebalance" or not trade, "Unexpected hold trade")
                _same(after, before + trade, "trade")
                gains[symbol] += before - balances[symbol]
                balances[symbol] = after
                marked += before
            _same(marked, wealth + fee, "gross wealth")
            _same(sum(balances.values()), wealth, "net holdings")
            costs -= fee
            if action == "rebalance":
                reset += wealth - previous
            else:
                hold += wealth - previous
            previous = wealth
        total = previous / initial - 1
        _same((sum(gains.values()) + costs) / initial, total, "asset attribution")
        _same((reset + hold) / initial, total, "reset attribution")
        return dict(assets={k: str(v/initial) for k, v in gains.items()}, costs=str(costs/initial),
                    total=str(total), reset=str(reset/initial), hold=str(hold/initial))
