"""P26.3 four continuous ETF/BIL accounts on the January 2020–December 2025 test dates."""

from decimal import Context, Decimal as D, localcontext

from quantlab import forecast_model, strategy_account, strategy_walk
from quantlab.allocation_grid import WEIGHTS
from quantlab.historian import require
from quantlab.research_engine import _ledger_number
from quantlab.strategy_audit import _same
from quantlab.transfer_audit import _factor, _net
from quantlab.transfer_forecast import SYMBOLS


def _orders(slots, choices, predictions):
    fills = [s for s in slots if s["fill_date"] >= "2020-01-01"]
    require(len(fills) == 72 and isinstance(choices, list) and len(choices) == 6, "Incomplete annual mandates")
    weights = {}
    for year, slot, choice in zip(range(2020, 2026), fills[::12], choices, strict=True):
        require(isinstance(choice, dict) and type(choice.get("year")) is int and choice["year"] == year
                and choice.get("fill_date") == slot["fill_date"]
                and choice.get("through", slot["signal_date"]) == slot["signal_date"]
                and type(choice.get("weight_percent")) is int and choice["weight_percent"] in WEIGHTS,
                "Incorrect annual mandate or execution date")
        weights[year] = D(choice["weight_percent"]) / 100
    days = [s["fill_date"] for s in fills]
    return dict(annual={d: weights[int(d[:4])] for d in days},
                initial=dict.fromkeys(days, weights[2020]),
                ewma={p["fill_date"]: D(p["ewma_weight"]) for p in predictions if p["fill_date"] >= days[0]},
                passive={days[0]: D(".8")})


def _audit(panel, symbol, choices, predictions, slip, key, rows):
    # Reconstruct dates and targets independently of the orders given to the account.
    prices = panel[symbol]
    start = next(i for i, r in enumerate(prices) if r["date"][:4] == "2020")
    recent = {p["signal_date"]: D(p["ewma_weight"]) for p in predictions}
    rate = D(5 + int(slip)) / 10000
    asset = bills = D(0)
    for i, row in zip(range(start, len(prices)), rows, strict=True):
        day, prior = prices[i]["date"], prices[i - 1]["date"]
        entry = i == start
        if not entry:
            asset *= _factor(prices[i - 1], prices[i])
            bills *= _factor(panel["BIL"][i - 1], panel["BIL"][i])
        action = "entry" if entry else "rebalance" if key != "passive" and day[:7] != prior[:7] else "hold"
        require(row["date"] == day and row["action"] == action and set(row["sleeves"]) == {symbol, "BIL"},
                "Incorrect annual execution calendar or sleeves")
        if action != "hold":
            if key == "ewma":
                target = recent[prior]
            elif key == "passive":
                target = D(".8")
            else:
                j = int(day[:4]) - 2020 if key == "annual" else 0
                target = D(choices[j]["weight_percent"]) / 100
            net = D(10000) / (1 + rate) if entry else _net(asset, bills, target, rate)
            after = net * target
            traded = abs(after - asset) + abs(net - after - bills)
            asset, bills = after, net - after
        else:
            traded = D(0)
        _same(_ledger_number(row, "wealth_usd"), asset + bills, "annual wealth")
        _same(_ledger_number(row, "cost_usd"), traded * rate, "annual cost")
        for ticker, balance in ((symbol, asset), ("BIL", bills)):
            _same(_ledger_number(row["sleeves"][ticker], "after_usd"), balance, "annual holding")


def evaluate(panel, symbol, predictions, choices, slip):
    """Trade the caller's verified annual choices and three controls from identical starting cash."""
    require(symbol in SYMBOLS and isinstance(panel, dict) and set(panel) == {symbol, "BIL"},
            "Expected one transfer ETF and BIL")
    require(slip in ("0", "10"), "Expected 0 or 10 bp slippage")
    slots = strategy_walk.schedule(strategy_walk.sessions(), "volatility")
    with localcontext(Context(prec=80)):
        require(predictions == forecast_model.predict(panel, slots, symbol=symbol), "Incorrect P24 forecasts")
        mandates = _orders(slots, choices, predictions)
        result = {}
        for key, orders in mandates.items():
            rows = strategy_account.ledger(panel, orders, symbol=symbol, fee_bp="5", slippage_bp=slip)
            _audit(panel, symbol, choices, predictions, slip, key, rows)
            result[key] = rows
        return result
