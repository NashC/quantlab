"""P24 replay of the six fixed P22 accounts for one named ETF alongside BIL."""

from decimal import Context, Decimal as D, localcontext

from quantlab import forecast_model, strategy_account, strategy_audit, strategy_walk
from quantlab.historian import require
from quantlab.transfer_forecast import SYMBOLS


def _check_costs(ordinary, stressed, symbol):
    """Extra slippage lowers wealth without changing weights or gross returns."""
    for before, after in zip(ordinary, stressed, strict=True):
        require(D(after["wealth_usd"]) < D(before["wealth_usd"]), "Slippage did not reduce wealth")
        strategy_audit._same(after["gross_return"], D(before["gross_return"]), "cost-only gross return")
        for sleeve in (symbol, "BIL"):
            strategy_audit._same(after["sleeves"][sleeve]["weight"], D(before["sleeves"][sleeve]["weight"]),
                                 "cost-only exposure")


def evaluate(panel, symbol, predictions):
    """Execute a verified forecast stream at both P22 costs and return daily ledgers."""
    require(symbol in SYMBOLS and set(panel) == {symbol, "BIL"}, "Expected one transfer ETF and BIL")
    days = strategy_walk.sessions()
    slots = strategy_walk.schedule(days, "volatility")
    # A valid schedule alone would allow using another ETF's forecast stream.
    require(predictions == forecast_model.predict(panel, slots, symbol=symbol),
            "Transfer forecasts differ from the scheduled ETF forecasts")
    entry = slots[0]["fill_date"]
    dates = days[days.index(entry):]
    targets = {key: {p["fill_date"]: D(p[f"{key}_weight"]) for p in predictions}
               for key in ("baseline", "ewma")}
    targets["passive"] = {entry: D(".8")}

    ledgers = {}
    with localcontext(Context(prec=80)):
        for slip in ("0", "10"):
            for key, orders in targets.items():
                # The shared account independently reconciles every action, raw
                # close, cash flow, fill weight and cost through research_engine.
                rows = strategy_account.ledger(panel, orders, symbol=symbol, fee_bp="5", slippage_bp=slip)
                require([r["date"] for r in rows] == dates, "Unmatched transfer sessions")
                if slip == "10":
                    _check_costs(ledgers[key, "0"], rows, symbol)
                ledgers[key, slip] = rows
    return ledgers
