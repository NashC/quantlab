"""P56.2–3 Transfer the fixed P19 monthly rule and retain matched controls."""

from decimal import Decimal as D

from quantlab import strategy_account, strategy_walk
from quantlab.historian import require


def evaluate(panel, symbol):
    """Use the same 252-session targets at both costs, buying at the next close."""
    require(isinstance(symbol, str) and symbol.strip() == symbol and symbol and symbol != "BIL"
            and isinstance(panel, dict) and panel.keys() == {symbol, "BIL"},
            "Expected one risky ETF and BIL")
    days = strategy_walk.sessions()
    require(all(isinstance(rows, list) and len(rows) == len(days)
                and all(isinstance(row, dict) and row.get("date") == day
                        for row, day in zip(rows, days)) for rows in panel.values()),
            "Incomplete momentum calendar")
    fills = strategy_walk.schedule(days, "momentum")
    plan = dict(rule="momentum", lookback=252, fills=fills)
    # P19 labels the risky allocation spy_weight even when fed another ETF.
    choices = strategy_walk.decisions(panel[symbol], plan)
    targets = {row["fill_date"]: D(row["spy_weight"]) for row in choices}
    orders = dict(strategy=targets, benchmark={min(targets): D("0.8")},
                  monthly=dict.fromkeys(targets, D("0.8")))
    accounts = {
        fee: {label: strategy_account.ledger(panel, weights, symbol=symbol, fee_bp=fee)
              for label, weights in orders.items()} for fee in ("5", "15")
    }
    return targets, accounts
